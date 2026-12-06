# Saimo TV — Auto-Updater OTA para LG Smart TV 2016–2019 (webOS 3.5)

Sistema 100% automático de atualizações **OTA (Over-The-Air)** para rodar o **Saimo TV** em Smart TVs LG antigas (webOS 3.0 / 3.5 / 4.0 · Chromium 38–53) **sem precisar abrir o PC** quando o Saimo TV lança novas versões.

## Como funciona

1. **Robô no GitHub Actions (`.github/workflows/auto-update-ota.yml`):**
   - A cada **6 horas**, verifica o `versao.json` oficial em `SaimoTV/saimo-downloads`.
   - Quando sai versão nova, baixa o `SaimoTV-LG.ipk` oficial, valida o **SHA-256** e aplica automaticamente o adaptador universal (`adaptar_ipk_lg2017.py`).
   - Executa o **Quality Gate** (`node --check` + simulador Chromium 38/53 + testes de navegação, player, Dublado/Legendado, catálogo 50k+ e watchdog OTA). Se qualquer teste falhar, a publicação é abortada com segurança.
   - Publica `ota/saimo-tv.js` e `ota/manifest.json` no **GitHub Pages**, no **GitHub Releases** e no **jsDelivr CDN** (certificado Sectigo aceito nativamente em TVs LG 2017).

2. **Na TV (`ota-loader.js` dentro do `.ipk`):**
   - Ao abrir o app, consulta a última versão OTA com **dupla redundância SSL** (GitHub Pages → GitHub API + jsDelivr CDN).
   - Se houver versão nova, carrega o `saimo-tv.js` atualizado automaticamente pela internet.
   - **Proteção anti-travamento:** se a TV estiver sem internet ou se alguma atualização falhar ao iniciar, o app volta automaticamente para o `saimo-tv.js` local embutido no `.ipk`.

## Instalação única na TV

Instale o arquivo **`SaimoTV-LG-2017-webOS35-OTA.ipk`** (disponível em [Releases](https://github.com/alex000111/saimo-tv-lg2017-ota/releases/latest)) pelo **webOS Dev Manager** ou `ares-install`. Depois disso, as próximas atualizações chegam sozinhas na TV!
