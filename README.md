# Bot do Grupo VIP — acesso vitalício via Pix

Bot de Telegram que vende acesso **vitalício** ao seu grupo privado:

1. A pessoa abre o bot e toca em **Comprar acesso vitalício**.
2. O bot gera um Pix (copia e cola) pelo Asaas.
3. Quando o pagamento cai, o bot confirma sozinho e manda um **link de convite de uso único** para o grupo privado.
4. Quem já pagou nunca é cobrado de novo: o bot guarda isso num banco de dados local.

Preço padrão: **R$17,14** para o comprador = **R$14,99 líquidos para você** + taxa do Asaas embutida.
Nos **3 primeiros meses** a taxa do Asaas é menor (promocional), então nesse período você recebe um pouco **mais** que R$14,99 por venda. Se quiser, ajuste o preço no `.env` (variável `PRICE_BRL`).

---

## ⚠️ Segurança — leia antes de tudo

- O **token do Telegram** e a **chave do Asaas** são senhas. Quem tiver essas chaves controla seu bot e sua conta de cobrança.
- **Nunca** mande essas chaves para ninguém, nem cole em sites, nem poste print com elas aparecendo.
- Elas ficam só no arquivo `.env`, no seu computador/servidor. Não estão no código.
- Se vazar alguma chave: no Telegram, gere outra no @BotFather com `/revoke`; no Asaas, apague o token e crie outro.

---

## Passo 1 — Instalar o Python

1. Baixe o Python em https://www.python.org/downloads/ (versão 3.10 ou mais nova).
2. Na instalação no Windows, marque a caixinha **"Add Python to PATH"**.
3. Para conferir se deu certo, abra o terminal (Prompt de Comando / PowerShell / Terminal) e digite:

```
python --version
```

Tem que aparecer algo como `Python 3.12.x`.

## Passo 2 — Instalar as dependências do bot

Abra o terminal **dentro da pasta do bot** (`bot-grupo-vip`) e rode:

```
pip install -r requirements.txt
```

Isso instala as bibliotecas que o bot usa. Só precisa fazer uma vez.

## Passo 3 — Criar o arquivo `.env` com suas chaves

1. Na pasta do bot, copie o arquivo `.env.example` e renomeie a cópia para **`.env`** (só isso, sem nome antes do ponto).
2. Abra o `.env` com o Bloco de Notas e preencha:
   - `TELEGRAM_TOKEN` — o token que o @BotFather te mandou quando você criou o bot.
   - `ASAAS_API_KEY` — o token de API de **produção** que você gerou no Asaas (Configurações/Integrações → API).
   - `PRIVATE_GROUP_ID` — o ID do grupo privado (veja o Passo 4).
   - `ADMIN_ID` — o seu ID numérico do Telegram (veja o Passo 4).
   - `PRICE_BRL` — deixe `17.14` ou ajuste o preço.

## Passo 4 — Descobrir o ID do grupo e o seu ID

O bot precisa saber **qual é o grupo privado** para gerar o link de convite. O ID do grupo é um número negativo grande, tipo `-1001234567890`.

Jeito mais fácil, usando o próprio bot:

1. Primeiro descubra **o seu ID**: fale com o bot **@RawDataBot** no Telegram — ele responde com seus dados, incluindo o seu `id` numérico. Coloque esse número em `ADMIN_ID` no `.env`.
2. Adicione o seu bot ao **grupo privado** e promova ele a **administrador**, com permissão de **convidar membros** (sem isso ele não gera o link).
3. Rode o bot uma vez (Passo 5), entre no grupo privado e mande o comando `/id` lá dentro. O bot responde com o ID do chat — copie esse número para `PRIVATE_GROUP_ID` no `.env` e reinicie o bot.

> O comando `/id` só responde para quem estiver no `ADMIN_ID`, então ninguém mais vê esses números.

Alternativa: adicionar o @RawDataBot temporariamente ao grupo, ele mostra o ID do grupo, e depois você remove ele.

## Passo 5 — Rodar o bot

Com o terminal aberto na pasta do bot:

```
python bot.py
```

Se aparecer "Bot iniciado", está funcionando. Deixe essa janela aberta: **enquanto o programa estiver rodando, o bot responde**. Para parar, aperte `Ctrl+C`.

Teste falando com o bot no Telegram: mande `/start`.

## Passo 6 — Teste de R$1 antes de divulgar (importante!)

Antes de soltar o link do bot no grupo de prévias:

1. No `.env`, mude temporariamente `PRICE_BRL=1.00` e reinicie o bot.
2. Com **outra conta** do Telegram (ou peça para alguém de confiança), compre o acesso e pague o Pix de R$1.
3. Confira a tela do pagamento no banco: veja **qual nome aparece** para quem paga e se está do jeito que você quer.
4. Confirme que o link do grupo chegou e funcionou.
5. Volte `PRICE_BRL=17.14` e reinicie o bot.

Só divulgue depois desse teste passar.

---

## Como deixar o bot rodando 24 horas

O bot só funciona **enquanto o programa estiver ligado**. Se rodar no seu PC e desligar o PC, o bot para de responder e ninguém consegue comprar (quem já pagou continua no grupo normalmente).

Opções:

- **Seu PC ligado direto** — grátis, mas gasta energia e para se cair a internet/luz.
- **VPS barata** (servidor na nuvem, tipo Hostinger, Contabo, Hetzner) — geralmente R$15–40/mês, roda 24h. É a opção mais confiável para vender de verdade.
- **Railway (grátis para começar)** — roda na nuvem sem seu PC. Veja a seção **"Hospedar no Railway (grátis)"** abaixo, com o passo a passo completo e o cuidado obrigatório com o banco Postgres.
- **Raspberry Pi / celular velho em casa** — barato de manter ligado, mas depende da sua internet.

Para começar, teste no seu PC. Quando começar a vender, migre para uma VPS barata: é só copiar a pasta do bot (incluindo o `.env` e o `bot.db`) e rodar o mesmo comando lá.

> O arquivo `bot.db` guarda quem já pagou. Faça cópia de segurança dele de vez em quando — se perder esse arquivo, o bot "esquece" quem tem acesso.

---

## Hospedar no Railway (grátis) — pelo celular, sem computador

No Railway o bot roda na nuvem 24h, sem precisar do seu PC ligado.
O plano gratuito tem limites (créditos/mês) e as regras podem mudar,
então confira na sua conta; para começar e testar, serve.

> ⚠️ **O ponto mais importante desta seção:** o disco do Railway é
> **temporário (efêmero)**. Se o bot usar o banco local `bot.db`
> (SQLite), esse arquivo **some a cada redeploy/restart** e o bot
> esquece quem já pagou — a pessoa seria cobrada de novo e você perde
> o controle de quem tem acesso. Por isso, no Railway você **precisa**
> adicionar o banco **Postgres** do próprio Railway (passo 4 abaixo).
> O código já está pronto: se a variável `DATABASE_URL` existir, ele
> usa Postgres; sem ela, usa SQLite local.

### Passo 1 — Subir os arquivos num repositório GitHub PRIVADO

O Railway pega o código do GitHub. Não existe upload direto de arquivos
pelo painel para esse tipo de projeto, então o caminho é o GitHub:

1. Crie uma conta grátis em https://github.com (pelo navegador do celular).
2. Toque em **New repository**, dê um nome (ex.: `bot-grupo-vip`) e
   marque **Private** (privado). Crie o repositório.
3. Dentro do repositório, use **Add file → Upload files** e envie estes
   arquivos da pasta do bot: `bot.py`, `requirements.txt`, `Procfile`,
   `.gitignore` e `README.md`.
4. **NUNCA envie o arquivo `.env`** (nem print dele). Ele tem suas
   senhas. O `.gitignore` já bloqueia `.env` e `bot.db` em envios pelo
   Git, mas no upload manual pelo site é você quem escolhe os arquivos:
   confira a lista antes de confirmar. Token e chave **não vão** para o
   GitHub, nem em repositório privado — eles vão só no painel do
   Railway (passo 3).

### Passo 2 — Criar o projeto no Railway

1. Crie a conta em https://railway.app (dá para entrar com a conta do
   GitHub, o que já conecta os dois).
2. Toque em **New Project → Deploy from GitHub repo**.
3. Autorize o Railway a ver seus repositórios e escolha o
   `bot-grupo-vip`.
4. O Railway detecta que é Python, instala o `requirements.txt` e roda
   o comando do `Procfile`: `python bot.py`. É um processo contínuo
   (polling), **sem porta HTTP** — não precisa configurar domínio nem
   porta, e é normal não ter link de site para abrir.

### Passo 3 — Colar as variáveis (suas chaves) no painel

1. No projeto, abra o serviço do bot e vá na aba **Variables**.
2. Adicione uma por uma, com os mesmos nomes do `.env.example`:
   - `TELEGRAM_TOKEN` — token do @BotFather
   - `ASAAS_API_KEY` — token de produção do Asaas
   - `PRIVATE_GROUP_ID` — ID do grupo privado (número negativo)
   - `ADMIN_ID` — seu ID numérico do Telegram
   - `PRICE_BRL` — `17.14`
3. Não precisa de arquivo `.env` no Railway: o código lê direto dessas
   variáveis do painel.

### Passo 4 — Adicionar o Postgres (para não perder quem pagou)

1. No projeto do Railway, toque em **New → Database → PostgreSQL**.
2. Volte no serviço do bot, aba **Variables**, e adicione:
   - Nome: `DATABASE_URL`
   - Valor: `${{Postgres.DATABASE_URL}}`
     (escreva exatamente assim: é uma referência ao banco que você
     acabou de criar; se o serviço do banco tiver outro nome, troque
     `Postgres` pelo nome dele)
3. Com isso o bot guarda usuários e pagamentos no Postgres, que
   **sobrevive** a redeploys. Sem esse passo, volta o risco do disco
   temporário apagar o registro de quem pagou.

### Passo 5 — Deploy e teste

1. Depois de salvar as variáveis, o Railway faz o deploy sozinho
   (ou toque em **Deploy** se aparecer o botão).
2. Abra a aba **Deployments → View Logs** e procure a linha
   `Bot iniciado (banco: Postgres via DATABASE_URL)`. Se aparecer erro
   de variável faltando, volte ao passo 3 e confira os nomes.
3. No Telegram, abra seu bot e mande `/start`. Tem que aparecer o
   botão de compra.
4. Faça o **teste de R$1** antes de divulgar: mude `PRICE_BRL` para
   `1.00` nas Variables, espere o redeploy, compre com outra conta,
   confira o nome que aparece no Pix e se o link do grupo chega.
   Depois volte `PRICE_BRL` para `17.14`.

### Cuidados no Railway

- **Nunca** coloque token/chave no código, no GitHub ou em print.
  Eles vivem só na aba Variables.
- Cada alteração nas Variables ou no GitHub gera um novo deploy.
  Com o Postgres ligado, o registro de quem pagou não se perde.
- Se o plano gratuito acabar os créditos do mês, o bot para até
  renovar ou você assinar um plano. Fique de olho no painel.
- Para atualizar o código depois: suba o arquivo novo no repositório
  do GitHub e o Railway faz o deploy automaticamente.

---

## Problemas comuns

**"Faltam variáveis no arquivo .env"**
O `.env` não foi criado ou algum campo ficou vazio. Volte ao Passo 3.

**O bot não responde**
Confira se o programa está rodando no terminal e se o token no `.env` é o atual (se você revogou o token no BotFather, precisa colar o novo).

**Pagou e o link não chegou**
Espere 1 minuto e mande `/status` para o bot. A confirmação automática verifica a cada 10 segundos por até 30 minutos; o botão **"Já paguei"** verifica na hora.

**Erro pedindo CPF do comprador**
O bot cria o cliente no Asaas só com o nome do Telegram, sem pedir CPF de quem compra. Se a sua conta Asaas estiver configurada para exigir CPF/CNPJ em toda cobrança, a API recusa e o comprador vê uma mensagem amigável pedindo para falar com o administrador. Nesse caso, as alternativas são: (a) verificar nas configurações da conta Asaas se dá para desativar essa exigência; ou (b) pedir o CPF no bot antes de gerar a cobrança (isso exige uma alteração no código — peça ajuda antes de divulgar).

**O link de convite não foi gerado**
Quase sempre é permissão: o bot precisa ser **administrador do grupo privado** com permissão de convidar membros, e o `PRIVATE_GROUP_ID` precisa ser o ID certo daquele grupo.

---

## Comandos do bot

- `/start` — mostra o botão de compra (ou avisa que já tem acesso)
- `/status` — mostra se o acesso já está liberado / se há pagamento pendente
- `/ajuda` — lista de comandos
- `/id` — mostra o ID do chat (só responde para o admin)
