# Saimo TV — Auto-Updater OTA para LG Smart TV 2016–2019 (webOS 3.5)

Sistema 100% automático de atualizações **OTA (Over-The-Air)** para rodar o **Saimo TV** em Smart TVs LG antigas (webOS 3.0 / 3.5 / 4.0 · Chromium 38–53) **sem precisar abrir o PC** quando o Saimo TV lança novas versões.

## Como funciona

1. **Robô no GitHub Actions (`.github/workflows/auto-update-ota.yml`):**
   - A cada **2 horas**, verifica o `versao.json` oficial em `SaimoTV/saimo-downloads`.
   - Quando sai versão nova, baixa o `SaimoTV-LG.ipk` oficial, valida o **SHA-256** e aplica automaticamente o adaptador universal (`adaptar_ipk_lg2017.py`).
   - Executa o **Quality Gate** (`node --check` + simulador Chromium 38/53 + testes de navegação, player, Dublado/Legendado, catálogo 50k+, pareamento e watchdog OTA). Se qualquer teste falhar, a publicação é abortada com segurança.
   - Publica `ota/saimo-tv.js` e `ota/manifest.json` (com o SHA-256 do bundle) no **GitHub Pages**, no **GitHub Releases** e no **jsDelivr CDN** (certificado Sectigo aceito nativamente em TVs LG 2017).

2. **Na TV (`ota-loader.js` dentro do `.ipk`):**
   - Ao abrir o app, consulta a última versão OTA com **dupla redundância SSL** (GitHub Pages → GitHub API + jsDelivr CDN).
   - **Verificação SHA-256:** o `saimo-tv.js` baixado só é executado se o hash bater com o do manifest. Se um espelho entregar um arquivo diferente, tenta o outro; se nenhum bater, não executa nada remoto.
   - **Cache da última versão boa:** a versão OTA que abriu com sucesso fica guardada na TV (IndexedDB). Nas próximas aberturas ela é usada sem baixar de novo, e também serve quando a TV está sem internet.
   - **Proteção anti-travamento:** se uma atualização falhar ao iniciar, a tag é marcada como ruim e o app volta para a **última versão boa do cache** (ou, se não houver, para o `saimo-tv.js` embutido no `.ipk`).

3. **Saimo Connect (serviço `br.com.saimo.tv.service`, porta 8999):**
   - Cada TV gera um **ID próprio** na primeira execução (antes todas usavam o mesmo), então duas LGs na mesma casa não se confundem no celular.
   - **Pareamento:** um celular novo na rede só controla a TV depois de aprovado no controle remoto (pedido na tela: *Permitir* / *Recusar*). Aparelhos aprovados ficam lembrados; recusados ficam bloqueados por 10 minutos.

## Tela de diagnóstico

No controle remoto, aperte **Vermelho → Verde → Amarelo → Azul** (em até 4 segundos). Mostra a versão ativa, de onde veio, o resultado do hash, o cache, a tag marcada como ruim, o ID da TV, os celulares autorizados e os últimos erros.

- **Vermelho:** limpa o registro de erros
- **Verde:** esquece todos os celulares autorizados
- **OK / Voltar:** fecha

## Instalação na TV

Instale o arquivo **`SaimoTV-LG-2017-webOS35-OTA.ipk`** (disponível em [Releases](https://github.com/alex000111/saimo-tv-lg2017-ota/releases/latest)) pelo **webOS Dev Manager** ou `ares-install`. Depois disso, as próximas atualizações do app chegam sozinhas na TV.

> Mudanças no `ota-loader.js` ou no `saimo_service.js` ficam dentro do `.ipk` e só chegam reinstalando. Mudanças no app (`saimo-tv.js`) chegam pelo OTA.

```bash
# com o webOS CLI (ares) e a TV já cadastrada como "tv"
ares-install --device tv SaimoTV-LG-2017-webOS35-OTA.ipk
```

## Auto-reparo por IA (opcional)

Quando uma versão nova do Saimo quebra algum ajuste, o robô pode pedir a uma IA uma correção e só a publica se passar 100% no Quality Gate. A IA usada é o **Gemini** (o GitHub Models, usado antes, foi descontinuado em 30/07/2026).

1. Crie uma chave grátis em [Google AI Studio](https://aistudio.google.com/apikey).
2. No GitHub: **Settings → Secrets and variables → Actions → New repository secret**, nome `GEMINI_API_KEY`.
3. Para testar: **Actions → Auto-Update Saimo TV LG 2017 (OTA) → Run workflow**, marque **testar_ia**. Não publica nada.

Sem a chave, o robô continua funcionando: se algo quebrar, ele não publica e abre uma issue.
