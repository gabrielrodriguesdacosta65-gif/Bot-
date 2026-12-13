#!/usr/bin/env python3
"""
Bot de venda de acesso VITALÍCIO a grupo privado do Telegram.

Fluxo:
  /start -> botão "Comprar acesso vitalício"
         -> cria cobrança Pix no Asaas e manda o copia-e-cola
         -> confirma o pagamento por polling (verificação automática)
            ou pelo botão "Já paguei"
         -> gera link de convite de uso único para o grupo privado

Segredos (token do Telegram e chave do Asaas) vêm de variáveis de
ambiente: do arquivo .env no uso local, ou do painel Variables do
Railway em produção. Nunca cole esses valores neste código e nunca
compartilhe com ninguém.

Banco de dados: se DATABASE_URL estiver definida (Postgres do Railway),
usa Postgres, que sobrevive a redeploys. Sem ela, usa SQLite local
(bot.db) — atenção: no Railway o filesystem é efêmero e o bot.db some
em redeploy, apagando o registro de quem pagou.
"""

import asyncio
import logging
import os
import sqlite3
from datetime import datetime, timedelta, timezone

import requests
from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

# ---------------------------------------------------------------------------
# Configuração (variáveis de ambiente)
#
# Local: lidas do arquivo .env (veja o .env.example).
# Railway: lidas do painel Variables do serviço. load_dotenv() NÃO
# sobrescreve variáveis já definidas no ambiente, então em produção
# quem manda é o painel, mesmo sem arquivo .env.
# ---------------------------------------------------------------------------

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
ASAAS_API_KEY = os.getenv("ASAAS_API_KEY", "").strip()
PRIVATE_GROUP_ID = os.getenv("PRIVATE_GROUP_ID", "").strip()
ADMIN_ID = os.getenv("ADMIN_ID", "").strip()
# Preço cobrado do comprador. R$17,14 = R$14,99 líquidos para o vendedor
# + taxa do Asaas embutida (taxa padrão do Pix recebido).
PRICE_BRL = float(os.getenv("PRICE_BRL", "17.14"))

ASAAS_BASE_URL = "https://api.asaas.com/v3"
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot.db")
# Se definida (ex.: Postgres do Railway), o bot usa Postgres em vez de
# SQLite. No Railway, aponte para a variável do banco:
# DATABASE_URL=${{Postgres.DATABASE_URL}}
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
USE_POSTGRES = DATABASE_URL.startswith(("postgres://", "postgresql://"))

# Polling: verificar o pagamento a cada 10s por até 30 minutos.
POLL_INTERVAL_SECONDS = 10
POLL_TIMEOUT_SECONDS = 30 * 60

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Banco de dados
#
# Padrão local: SQLite (arquivo bot.db ao lado do código).
# Produção no Railway: defina DATABASE_URL apontando para o Postgres do
# projeto. O filesystem do Railway é EFÊMERO: sem Postgres, o bot.db é
# apagado a cada redeploy/restart e o bot esquece quem já pagou.
# As funções abaixo usam "?" como marcador; no Postgres ele é convertido
# para "%s" automaticamente.
# ---------------------------------------------------------------------------

def db_connect():
    if USE_POSTGRES:
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(DATABASE_URL, row_factory=dict_row)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


class _Cursor:
    """Executa SQL traduzindo os marcadores para o banco em uso."""

    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql, params=()):
        if USE_POSTGRES:
            sql = sql.replace("?", "%s")
            sql = sql.replace(
                "INSERT OR IGNORE INTO payments",
                "INSERT INTO payments",
            )
            if "INSERT INTO payments" in sql and "ON CONFLICT" not in sql:
                sql = sql.rstrip().rstrip(";") + (
                    " ON CONFLICT (asaas_payment_id) DO NOTHING"
                )
        return self._conn.execute(sql, params)


def _db():
    """Contexto simples: abre conexão e devolve (conexão, cursor)."""
    conn = db_connect()
    return conn, _Cursor(conn)


def db_init() -> None:
    id_type = "BIGSERIAL PRIMARY KEY" if USE_POSTGRES else (
        "INTEGER PRIMARY KEY AUTOINCREMENT"
    )
    big_int = "BIGINT" if USE_POSTGRES else "INTEGER"
    conn, cur = _db()
    with conn:
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS users (
                telegram_id   {big_int} PRIMARY KEY,
                username      TEXT,
                first_name    TEXT,
                asaas_customer_id TEXT,
                has_access    INTEGER NOT NULL DEFAULT 0,
                access_granted_at TEXT,
                created_at    TEXT NOT NULL
            )
            """
        )
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS payments (
                id            {id_type},
                telegram_id   {big_int} NOT NULL,
                asaas_payment_id TEXT NOT NULL UNIQUE,
                value         REAL NOT NULL,
                status        TEXT NOT NULL,
                created_at    TEXT NOT NULL,
                paid_at       TEXT
            )
            """
        )
    conn.close()


def db_upsert_user(user) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn, cur = _db()
    with conn:
        cur.execute(
            """
            INSERT INTO users (telegram_id, username, first_name, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name
            """,
            (user.id, user.username, user.first_name, now),
        )


def db_get_user(telegram_id: int):
    conn, cur = _db()
    try:
        return cur.execute(
            "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
        ).fetchone()
    finally:
        conn.close()


def db_set_asaas_customer(telegram_id: int, customer_id: str) -> None:
    conn, cur = _db()
    with conn:
        cur.execute(
            "UPDATE users SET asaas_customer_id = ? WHERE telegram_id = ?",
            (customer_id, telegram_id),
        )


def db_record_payment(telegram_id: int, payment_id: str, value: float) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn, cur = _db()
    with conn:
        cur.execute(
            """
            INSERT OR IGNORE INTO payments
                (telegram_id, asaas_payment_id, value, status, created_at)
            VALUES (?, ?, ?, 'PENDING', ?)
            """,
            (telegram_id, payment_id, value, now),
        )


def db_mark_paid(payment_id: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn, cur = _db()
    with conn:
        cur.execute(
            "UPDATE payments SET status = 'PAID', paid_at = ? "
            "WHERE asaas_payment_id = ?",
            (now, payment_id),
        )


def db_grant_access(telegram_id: int) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn, cur = _db()
    with conn:
        cur.execute(
            "UPDATE users SET has_access = 1, access_granted_at = ? "
            "WHERE telegram_id = ?",
            (now, telegram_id),
        )


def db_pending_payment(telegram_id: int):
    conn, cur = _db()
    try:
        return cur.execute(
            """
            SELECT * FROM payments
            WHERE telegram_id = ? AND status = 'PENDING'
            ORDER BY id DESC LIMIT 1
            """,
            (telegram_id,),
        ).fetchone()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Asaas API
# ---------------------------------------------------------------------------

class AsaasError(Exception):
    """Erro amigável da API do Asaas (sem vazar a chave nos logs)."""


def asaas_headers() -> dict:
    return {
        "access_token": ASAAS_API_KEY,
        "Content-Type": "application/json",
        "User-Agent": "bot-grupo-vip",
    }


def asaas_request(method: str, path: str, **kwargs) -> dict:
    """Chama a API do Asaas e traduz erros para mensagens amigáveis."""
    try:
        response = requests.request(
            method,
            f"{ASAAS_BASE_URL}{path}",
            headers=asaas_headers(),
            timeout=30,
            **kwargs,
        )
    except requests.RequestException:
        logger.exception("Falha de rede ao chamar o Asaas")
        raise AsaasError(
            "Não consegui falar com o sistema de pagamento agora. "
            "Tenta de novo em alguns minutos."
        )

    if response.status_code >= 400:
        # Registra só o status e o corpo do erro (nunca os headers/chave).
        logger.error(
            "Asaas respondeu %s em %s: %s",
            response.status_code,
            path,
            response.text[:500],
        )
        # Caso comum: conta exigindo CPF/CNPJ do cliente na cobrança.
        if "cpfCnpj" in response.text or "CPF" in response.text:
            raise AsaasError(
                "O sistema de pagamento pediu o CPF do comprador para "
                "gerar a cobrança. Fala com o administrador do bot "
                "para resolver."
            )
        raise AsaasError(
            "O sistema de pagamento recusou a cobrança agora. "
            "Tenta de novo em alguns minutos ou fala com o administrador."
        )

    return response.json()


def asaas_get_or_create_customer(user) -> str:
    """Reaproveita o cliente do Asaas já criado ou cria um novo.

    Usa só o nome do Telegram, sem pedir CPF do comprador. Se a conta
    Asaas estiver configurada para exigir CPF/CNPJ, a API retorna erro
    e o usuário recebe a mensagem amigável acima (veja o README).
    """
    row = db_get_user(user.id)
    if row is not None and row["asaas_customer_id"]:
        return row["asaas_customer_id"]

    name = (user.first_name or "Cliente").strip() or "Cliente"
    if user.username:
        name = f"{name} (@{user.username})"

    data = asaas_request(
        "POST",
        "/customers",
        json={
            "name": name,
            "externalReference": str(user.id),
            "notificationDisabled": True,
        },
    )
    customer_id = data["id"]
    db_set_asaas_customer(user.id, customer_id)
    return customer_id


def asaas_create_pix_charge(user) -> dict:
    """Cria a cobrança Pix e devolve {payment_id, pix_payload}."""
    customer_id = asaas_get_or_create_customer(user)
    due_date = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()

    payment = asaas_request(
        "POST",
        "/payments",
        json={
            "customer": customer_id,
            "billingType": "PIX",
            "value": PRICE_BRL,
            "dueDate": due_date,
            "description": "Acesso vitalício ao grupo privado",
            "externalReference": str(user.id),
        },
    )
    payment_id = payment["id"]
    db_record_payment(user.id, payment_id, PRICE_BRL)

    qr = asaas_request("GET", f"/payments/{payment_id}/pixQrCode")
    payload = qr.get("payload", "")
    if not payload:
        raise AsaasError(
            "A cobrança foi criada, mas o código Pix não veio. "
            "Tenta de novo em alguns minutos."
        )
    return {"payment_id": payment_id, "pix_payload": payload}


def asaas_payment_status(payment_id: str) -> str:
    data = asaas_request("GET", f"/payments/{payment_id}")
    return data.get("status", "")


def is_paid_status(status: str) -> bool:
    return status in ("RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH")


# ---------------------------------------------------------------------------
# Liberação do acesso
# ---------------------------------------------------------------------------

async def grant_access_and_send_invite(
    context: ContextTypes.DEFAULT_TYPE, telegram_id: int, payment_id: str
) -> None:
    """Marca como pago, gera link de uso único e envia ao comprador."""
    db_mark_paid(payment_id)
    db_grant_access(telegram_id)

    expire_date = datetime.now(timezone.utc) + timedelta(hours=24)
    try:
        invite = await context.bot.create_chat_invite_link(
            chat_id=int(PRIVATE_GROUP_ID),
            member_limit=1,  # uso único: só o comprador entra com esse link
            expire_date=expire_date,
            name=f"acesso-{telegram_id}",
        )
        link = invite.invite_link
    except Exception:
        logger.exception("Falha ao gerar link de convite")
        await context.bot.send_message(
            chat_id=telegram_id,
            text=(
                "✅ Pagamento confirmado! Seu acesso vitalício está garantido.\n\n"
                "Tive um problema para gerar seu link de entrada agora. "
                "Chama o administrador que ele te coloca no grupo manualmente."
            ),
        )
        return

    await context.bot.send_message(
        chat_id=telegram_id,
        text=(
            "✅ Pagamento confirmado! Bem-vindo(a)!\n\n"
            "Seu acesso é VITALÍCIO. Entra no grupo privado por este link "
            "(ele funciona uma única vez e expira em 24h, então usa agora):\n\n"
            f"{link}"
        ),
    )


async def poll_payment(
    context: ContextTypes.DEFAULT_TYPE, telegram_id: int, payment_id: str
) -> None:
    """Verifica o pagamento a cada 10s por até 30 minutos."""
    elapsed = 0
    while elapsed < POLL_TIMEOUT_SECONDS:
        await asyncio.sleep(POLL_INTERVAL_SECONDS)
        elapsed += POLL_INTERVAL_SECONDS

        row = db_get_user(telegram_id)
        if row is not None and row["has_access"]:
            return  # já liberado (ex.: pelo botão "Já paguei")

        try:
            status = await asyncio.to_thread(asaas_payment_status, payment_id)
        except AsaasError:
            continue  # falha temporária: tenta de novo no próximo ciclo

        if is_paid_status(status):
            await grant_access_and_send_invite(context, telegram_id, payment_id)
            return

    # Tempo esgotado: avisa sem cancelar nada (o botão continua valendo).
    row = db_get_user(telegram_id)
    if row is None or not row["has_access"]:
        await context.bot.send_message(
            chat_id=telegram_id,
            text=(
                "Ainda não vi a confirmação do seu Pix por aqui. "
                "Se você já pagou, toca em \"Já paguei\" na mensagem da "
                "cobrança ou manda /status. Se não pagou, é só gerar "
                "uma nova cobrança no /start."
            ),
        )


# ---------------------------------------------------------------------------
# Comandos e botões
# ---------------------------------------------------------------------------

def price_label() -> str:
    return f"R${PRICE_BRL:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    db_upsert_user(user)
    row = db_get_user(user.id)

    if row is not None and row["has_access"]:
        await update.message.reply_text(
            "✅ Você já tem acesso VITALÍCIO ao grupo privado. "
            "Não precisa pagar de novo!\n\n"
            "Se perdeu o link de entrada, fala com o administrador."
        )
        return

    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"Comprar acesso vitalício — {price_label()}",
                    callback_data="comprar",
                )
            ]
        ]
    )
    await update.message.reply_text(
        "👋 Olá! Aqui você compra o acesso VITALÍCIO ao nosso grupo privado.\n\n"
        f"💰 Valor: {price_label()} (pagamento único via Pix, sem mensalidade)\n"
        "♾️ Depois de pagar, você entra no grupo e fica para sempre.\n\n"
        "Toca no botão abaixo para gerar o Pix:",
        reply_markup=keyboard,
    )


async def status_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    db_upsert_user(user)
    row = db_get_user(user.id)

    if row is not None and row["has_access"]:
        await update.message.reply_text(
            "✅ Status: acesso VITALÍCIO ativo. Você já está liberado(a)!"
        )
        return

    pending = db_pending_payment(user.id)
    if pending is not None:
        try:
            status = await asyncio.to_thread(
                asaas_payment_status, pending["asaas_payment_id"]
            )
        except AsaasError as exc:
            await update.message.reply_text(str(exc))
            return
        if is_paid_status(status):
            await grant_access_and_send_invite(
                context, user.id, pending["asaas_payment_id"]
            )
            return
        await update.message.reply_text(
            "⏳ Status: cobrança gerada, aguardando pagamento do Pix. "
            "Assim que cair, eu te mando o link do grupo automaticamente."
        )
        return

    await update.message.reply_text(
        "Status: você ainda não tem acesso. Manda /start para comprar."
    )


async def ajuda(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Comandos:\n"
        "/start — comprar o acesso vitalício\n"
        "/status — ver se seu acesso já está liberado\n"
        "/ajuda — esta mensagem\n\n"
        "Pagou e não recebeu o link? Espera 1 minutinho e manda /status. "
        "Se continuar, chama o administrador."
    )


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Mostra o ID do chat atual — só para o administrador (ADMIN_ID)."""
    user = update.effective_user
    if not ADMIN_ID or str(user.id) != ADMIN_ID:
        return  # ignora silenciosamente quem não é admin
    await update.message.reply_text(
        f"ID deste chat: {update.effective_chat.id}\n"
        f"Seu ID de usuário: {user.id}"
    )


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    user = query.from_user
    db_upsert_user(user)

    if query.data == "comprar":
        row = db_get_user(user.id)
        if row is not None and row["has_access"]:
            await query.message.reply_text(
                "✅ Você já tem acesso vitalício. Não precisa pagar de novo!"
            )
            return

        await query.message.reply_text("Gerando seu Pix, um instante…")
        try:
            charge = await asyncio.to_thread(asaas_create_pix_charge, user)
        except AsaasError as exc:
            await query.message.reply_text(str(exc))
            return

        keyboard = InlineKeyboardMarkup(
            [[InlineKeyboardButton("✅ Já paguei", callback_data="ja_paguei")]]
        )
        await query.message.reply_text(
            f"Pix de {price_label()} gerado! Copia o código abaixo e cola "
            "no app do seu banco (Pix copia e cola):"
        )
        # Código em mensagem separada para facilitar copiar com um toque.
        await query.message.reply_text(charge["pix_payload"])
        await query.message.reply_text(
            "Depois de pagar, eu confirmo sozinho e te mando o link do "
            "grupo. Se quiser acelerar, toca no botão:",
            reply_markup=keyboard,
        )

        # Verificação automática em segundo plano.
        asyncio.create_task(
            poll_payment(context, user.id, charge["payment_id"])
        )

    elif query.data == "ja_paguei":
        row = db_get_user(user.id)
        if row is not None and row["has_access"]:
            await query.message.reply_text(
                "✅ Seu acesso vitalício já está liberado!"
            )
            return

        pending = db_pending_payment(user.id)
        if pending is None:
            await query.message.reply_text(
                "Não achei nenhuma cobrança sua por aqui. "
                "Manda /start para gerar o Pix."
            )
            return

        try:
            status = await asyncio.to_thread(
                asaas_payment_status, pending["asaas_payment_id"]
            )
        except AsaasError as exc:
            await query.message.reply_text(str(exc))
            return

        if is_paid_status(status):
            await grant_access_and_send_invite(
                context, user.id, pending["asaas_payment_id"]
            )
        else:
            await query.message.reply_text(
                "⏳ Ainda não caiu por aqui. O Pix costuma confirmar em "
                "segundos, mas pode levar alguns minutos. "
                "Espera um pouco e toca de novo, ou manda /status."
            )


# ---------------------------------------------------------------------------
# Inicialização
# ---------------------------------------------------------------------------

def main() -> None:
    missing = []
    if not TELEGRAM_TOKEN:
        missing.append("TELEGRAM_TOKEN")
    if not ASAAS_API_KEY:
        missing.append("ASAAS_API_KEY")
    if not PRIVATE_GROUP_ID:
        missing.append("PRIVATE_GROUP_ID")
    if missing:
        raise SystemExit(
            "Faltam variáveis de ambiente: "
            + ", ".join(missing)
            + ". Local: preencha o arquivo .env. "
            "Railway: preencha em Variables no painel do serviço. "
            "Veja o README.md."
        )

    db_init()

    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("status", status_cmd))
    app.add_handler(CommandHandler("ajuda", ajuda))
    app.add_handler(CommandHandler("id", id_cmd))
    app.add_handler(CallbackQueryHandler(on_button))

    logger.info(
        "Bot iniciado (banco: %s).",
        "Postgres via DATABASE_URL" if USE_POSTGRES else "SQLite local",
    )
    app.run_polling()


if __name__ == "__main__":
    main()
