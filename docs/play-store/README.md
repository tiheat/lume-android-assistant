# Mídias da página do app na Play Store (Lume)

Material para a página de detalhes de **Lume – Android Assistant** (`com.tiago.lume`, app privado/teste
interno). O MCP do Play Console só lista imagens e não faz upload: suba os arquivos abaixo à mão.

## Arquivos

| Arquivo | Dimensão / formato | Tamanho | Onde vai na Play Console |
| --- | --- | --- | --- |
| `icon-512.png` | 512×512, PNG 32 bits (RGBA, alfa 100% opaco), quadrado sem cantos arredondados | ~158 KB (máx. 1 MB) | Presença na loja → Listagem principal → **Ícone do app** |
| `feature-graphic-1024x500.jpg` | 1024×500, JPEG sem alfa | ~82 KB (máx. 15 MB) | Listagem principal → **Gráfico de destaque** |
| `screenshots/01-listening.jpg` | 1080×1920, JPEG (9:16) | ~220 KB | Listagem principal → **Capturas de tela do smartphone** |
| `screenshots/02-conversation.jpg` | idem | ~200 KB | idem |
| `screenshots/03-appearance.jpg` | idem | ~250 KB | idem |
| `screenshots/04-assistant.jpg` | idem | ~290 KB | idem |
| `screenshots/05-voice.jpg` | idem | ~270 KB | idem |

Ordem de upload dos screenshots: 01 → 05.

## O que cada screenshot mostra

1. **Escuta** – “Diga ‘oi, Lume’”: tela principal ouvindo a wake word (selo **Experimental**); o modo de escuta fica em Configurações (ADR 0034).
2. **Conversa** – pergunta e resposta por voz (“Que horas são em Tóquio?”, dado fictício).
3. **Aparência** – modo claro/escuro/sistema e os 4 temas (Creme, Maré, Lavanda, Floresta).
4. **Escuta** – Configurações → Sistema e permissões: modo de escuta (Desligada, Com o app aberto, Sempre), Parar escuta agora e bateria; assistente padrão logo abaixo (ADR 0034).
5. **Voz** – Configurações → Voz: voz no aparelho ou via LiteLLM e estilos (Lume, Suave, Animado).

Origem: as telas são os previews do Design System em `docs/design/lume-v2/previews/` (540×1200, dados
fictícios, sem URL, chave, rede, e-mail ou notificação reais), compostos num canvas 1080×1920 com
moldura de aparelho, fundo e fonte Nunito do Lume. Os previews são ampliados ~1,2× (ficam um pouco
menos nítidos que uma captura nativa). A tela de **Conexão** (URL/modelo/chave) ficou de fora de
propósito, para não arriscar mostrar endereço ou chave; se quiser, capture-a no emulador com dados
fictícios. O ícone vem de `ic_launcher_background.xml` + `ic_launcher_foreground.xml` (Creme), sem máscara.

## Requisitos conferidos (Play Console Help, dez/2026)

- Ícone: PNG 32 bits, 512×512, ≤ 1 MB, sem cantos arredondados/sombra (a Play aplica a máscara).
- Gráfico de destaque: 1024×500, JPEG ou PNG de 24 bits (sem alfa), ≤ 15 MB.
- Screenshots de telefone: 2 a 8, JPEG ou PNG 24 bits, 320–3840 px por lado, lado maior no máximo
  2× o menor (9:16 atende; para ser elegível a destaque em mais telas, a Play recomenda ≥ 1080 px).
- Sem promessa de recurso inexistente: textos limitam-se a wake word “oi, Lume” (experimental), voz em português,
  assistente padrão, temas e voz no aparelho/LiteLLM, que existem no app hoje.

## Como subir

1. Play Console → app Lume → **Crescer usuários → Presença na loja → Listagem principal da loja**.
2. Em *Ícone do app* envie `icon-512.png`; em *Gráfico de destaque* `feature-graphic-1024x500.jpg`.
3. Em *Capturas de tela do smartphone* arraste `screenshots/01…05` (nesta ordem) e **Salvar**.
4. Opcional: confira com o MCP do Play Console (listagem de imagens) depois do envio.

## Regenerar

`docs/play-store/src/generate.sh` (macOS + Google Chrome; usa `sips` e Python 3 da stdlib). Fontes em
`src/` (`icon.html`, `feature-graphic.html`, `shot.html`); textos dos screenshots dentro do `generate.sh`.
Troque a tela editando a linha correspondente (nome do preview em `docs/design/lume-v2/previews/`).

## Atualização do piloto de contribuição de voz (PR #103, issue #75, ADR 0035)

**Escopo desta entrega:** página opt-in **Ajude a melhorar o “oi, Lume”** (hub de
Configurações, grupo **Sobre**, logo acima de "Sobre o Lume"; não dentro da página Sobre)
(PR A), **política de privacidade v1.6** + `docs/legal/privacy-policy.html` regenerado (migração para `us-east1`/EUA, transferência internacional LGPD art. 33 e consentimento v4 `piloto-2026-12-31-v4`; a v1.5 ampliou o roteiro para 18 clipes obrigatórios, consentimento v3) e
migração do app para **Firebase Blaze** (Auth anônimo + App Check/Play Integrity + Functions
callables em `us-east1` + PUT OkHttp na URL V4 assinada; sem SDK Firebase Storage). A
linha e a página só aparecem em builds com a configuração Firebase completa injetada no build
(`VOICE_FIREBASE_PROJECT_ID`/`APPLICATION_ID`/`API_KEY`/`GCM_SENDER_ID`,
`VOICE_FIREBASE_REGION`, sem `google-services.json` obrigatório); sem configuração o recurso fica oculto. No release, o `release.yml`
repassa os seis `VOICE_FIREBASE_*` ao build e o preflight os exige fora de `dry_run` (issue #119). Decisões fechadas em
28/12/2026: **CC0 1.0** nos lotes aceitos, **áudio bruto privado/não publicado** e **Firebase
Blaze** (billing/cartão cientes); o PR #104 (endpoint próprio/NPM) foi fechado como superado. O
backend/ingestão Firebase está no branch/PR draft #105 (owner B; `tools/voice-pilot-firebase/`,
head atual `ea3429f`, `PRIVACY_FACTS.md` conferido). O projeto Firebase é **`lume-android-assistant`**
(plano Blaze já ativo); **migrado em 30/12/2026 para `us-east1` (EUA)** para usar a cota gratuita
(issue #129, [ADR 0036](../decisions/0036-migracao-us-east1-cota-free.md)): consumidor
`lume-android-assistant-voice-pilot-audio-use1`, Firestore `(default)` em `us-east1` com
`freeTier=true`, Functions/Scheduler/Logs em `us-east1` e recursos antigos em
`southamerica-east1` removidos. Release 0.1.10 publicado (tag `v0.1.10` em `400c37d`, run
`52897351089` `success`) e **smoke real no A32 validado** (issue #129); política v1.6 publicada no
mesmo URL e Data Safety mantido por decisão do usuário em 31/12/2026 (ADR 0036).

### Textos e screenshots da Play Store

- Enquanto o piloto não estiver disponível no build distribuído, **não anunciar** a contribuição na
  ficha da loja (sem promessa de recurso inexistente). Se o build de teste interno incluir a
  configuração Firebase, avaliar acrescentar uma frase curta (“contribuição de voz opcional em
  Configurações”, sem prometer dataset/modelo público) e um screenshot opcional da página de
  consentimento/opt-in.
- A descrição e a política **não devem afirmar** que nenhum áudio sai do aparelho quando o piloto
  estiver ativo: o áudio da conversa continua indo só ao servidor configurado pelo usuário por
  padrão; a contribuição opt-in vai ao Firebase/Google Cloud em nome do desenvolvedor (Google LLC
  como subprocessador) e é acessada pelo backend administrativo. “Sem conta” significa sem
  cadastro/login/e-mail/senha; o primeiro envio cria conta anônima do Firebase Auth com UID
  persistente pseudônimo (HMAC no servidor, fora do manifesto/export).
- Screenshots atuais (01–05) seguem válidos; prints atualizados da página/hub (consentimento v4,
  jornada de gravação/revisão, erros, recibos) estão em `docs/design/crowdsourcing/prints/` e em `docs/design/crowdsourcing.md`
  (não são arquivos finais da Play Store).
- **Licença × áudio:** lotes aceitos são CC0 1.0, mas o áudio bruto é privado/não publicado; não
  prometer dataset/modelo abertos (publicação futura de derivados é condicional e depende das
  licenças de `libritts_r`/`lessac`/RIR). Tombstones/metadados/hashes seguem até 2 anos após o fim do
  piloto (tombstones 2 anos da exclusão).

**Rejeitados/quarentena expirada:** em lotes rejeitados (em até 7 dias) e em quarentena sem moderação concluída (em até 30 dias), o **áudio** (ZIP/manifesto/clipes) é apagado; permanece até **2 anos após o fim do piloto** apenas o **registro técnico anonimizado do lote** — `batch_id`, `zip_sha256`/`clip_hashes`, datas, `consent.version`/`license`, `reason` e `delete_token_hash` (hash do token, nunca o token) — sem áudio, IDs crus, HMACs de install/session/UID, aparelho ou API.

### Matriz de Data Safety (Play Console → App content → Data safety)

| Categoria na Play | Dado | Coletado? | Compartilhado? | Finalidade | Observações |
| --- | --- | --- | --- | --- | --- |
| **Audio files → Voice or sound recordings** | Clipes da contribuição (5 “oi, Lume” + 13 frases parecidas = 18 clipes obrigatórios + ambiente opcional de 3 s; WAV 16 kHz mono) | **Sim, opcional e consentido** (opt-in desligado por padrão; só envia ao tocar em Enviar contribuição, tela aberta, sem background) | **Não** (Google/Firebase atua como subprocessador/serviço em nome do desenvolvedor, não para finalidade própria; muda para “Sim” só se houver dataset público, decisão condicional futura) | **App functionality** (melhorar a wake word “oi, Lume” e reduzir falsos disparos) | Em trânsito (HTTPS/TLS; URL V4 assinada de curta duração); o áudio não vai ao Sentry nem a logs de aplicação; exclusão possível pelo app **até o snapshot** e depois explicada no canal manual (áudio apagado na nuvem/export local e excluído de snapshots futuros; modelo treinado não desaprende); recepção incompleta 24 h, rejeitados 7 d, quarentena sem moderação 30 d, **todo áudio** (inclusive quarentena/aprovados/snapshots) removido em até 90 dias após o fim do piloto (piloto com teto de 90 d → áudio ≤ 180 dias do início); em +90 d as contas anônimas do Auth são apagadas e o HMAC do UID é destruído/rotacionado; o snapshot é congelado nos metadados/índices e não guarda áudio além de 90 d; sem coleta em segundo plano |
| **Device or other IDs** | **UID anônimo persistente do Firebase Authentication** (pseudônimo, HMAC no servidor), sinais de **App Check/Play Integrity** e identificadores técnicos das SDKs do Firebase (ex.: Firebase Installations/FID), `install_id` (UUID v4 aleatório persistente), modelo do aparelho sanitizado/API Android/versão do app/modelo | **Sim, opcional e consentido** (somente no fluxo da contribuição enviada; conta anônima criada só após consentimento, no primeiro envio) | **Não** para finalidade própria; Google/Firebase como subprocessador/SDK de terceiro (enquadrar Firebase Auth/App Check/Play Integrity/Functions/Firestore/Logging conforme a página oficial “Firebase data disclosure” da Play; conferir classificação no formulário) | **App functionality** (envio/limite e divisão de conjuntos treino/validação/teste) e **Security/fraud prevention** (App Check/Play Integrity, rate limit/abuso) | O UID não é e-mail/login/perfil nem ID de publicidade/hardware; o servidor guarda só HMAC (`contributor_id`/`owner_hmac`), não o UID cru nos metadados; não entra no manifesto/export; anonimizado no DELETE/rejeição/quarentena/purga; Google/Firebase processa metadados de conexão (IP/user agent) em logs de infraestrutura; no projeto, logs de requisição do Cloud Run/Functions com `remoteIp` são excluídos/desativados, logs de aplicação não têm corpo/áudio/ZIP/token/URL assinada/convite e ficam em bucket com retenção de 1 dia; IP não é persistido em texto puro no Firestore (só HMAC temporário de 48 h para rate limit); Admin Activity/internos do Google seguem prazos próprios (até 400 dias); região `us-east1` (Storage/Functions/Firestore, Estados Unidos) e transferência internacional aos EUA (LGPD, art. 33); Cloud Storage sem soft delete (retenção 0)/versionamento e Firestore sem PITR/backups agendados/backup de áudio (Firestore `freeTier=true`); após o cleanup ficam por até 2 anos o manifesto sanitizado já na validação (sem IDs crus; `install_id`/`session_id` viram HMACs `install_key`/`session_key`, sem `device`/`accepted_at`, e em +90 d esses HMACs de install/session saem do manifesto; índices de snapshot mantêm `contributor_id`/`session_key` HMAC até 2 anos), índices de snapshot com `contributor_id`/`session_key` HMAC (sem IDs crus/device/`accepted_at`), tombstones e hashes de dedupe (tombstones 2 anos da exclusão); backups privados e export local com a mesma retenção (áudio ≤ 90 d pós-piloto; metadados até 2 anos) |
| **Dados técnicos do aparelho/app** | Versão do app, wake model/hash, modelo do aparelho sanitizado/API Android e métricas/hashes dos clipes (duração, nível, clipping, VAD, SHA-256) | **Sim, opcional e consentido** (no manifesto da contribuição enviada; `device.model` sanitizado) | **Não** para finalidade própria; Google/Firebase como subprocessador | **App functionality** e **Security/fraud prevention** (limite/abuso, integridade do lote) | Sem nome, e-mail, conta, localização, contatos, publicidade, IMEI/serial/`ANDROID_ID`; sem coleta em background |
| Relatórios técnicos de erro (já existente) | Dados técnicos do app/aparelho, relatórios de erro/Sentry | Sim, builds de release, sem áudio/conteúdo | Não | App functionality / Diagnostics | Sem áudio, incluindo o áudio da contribuição; Sentry não armazena IP |

Notas para o formulário: **criptografia em trânsito = Sim** (TLS/HTTPS; URL assinada de PUT);
**exclusão de dados = Sim** — pelo app até o snapshot; depois do snapshot, o app devolve
`SNAPSHOTTED` e o canal manual de privacidade (e-mail com `batch_id`) apaga o áudio bruto na nuvem
e no export local e exclui o lote de snapshots futuros, sem “desaprender” modelo treinado; **sem
coleta em segundo plano**. **Google/Firebase** (Google LLC) é subprocessador/terceiro de
infraestrutura (Auth anônimo, App Check/Play Integrity, Cloud Storage, Cloud Functions, Cloud
Firestore e Cloud Logging) e processa metadados de conexão; o app/funções não persistem IP em
texto puro e os logs de requisição com `remoteIp` são excluídos/desativados no projeto. O áudio/metadados ficam em `us-east1` (Estados Unidos), o que caracteriza transferência
internacional de dados aos EUA (LGPD, art. 33), além dos serviços globais do Google. Revisar com a página oficial “Firebase data disclosure” (Auth, App Check,
Functions; a BoM traz Firebase Installations) e registrar a conferência no PR. Se o usuário
escolher áudio bruto público no futuro, trocar “não compartilhado” e atualizar política/Data
Safety antes.

### Passos manuais no Play Console (estado em 31/12/2026)

1. **Política v1.6 — feito (31/12/2026):** `docs/legal/privacy-policy.html` (gerado de
   `docs/legal/privacy-policy.md` com `python3 docs/legal/build-html.py`) publicado no GitHub Pages
   no **mesmo URL** `https://tiheat.github.io/lume-android-assistant/legal/privacy-policy.html`.
   Manter/confirmar a URL em **Configurar → Política do app → Política de privacidade**, na ficha
   da loja, e os dados de contato (**e-mail** `home.assistant@tieuil.com.br`, **site**
   `https://github.com/tiheat/lume-android-assistant` e política).
2. **Data safety — decidido em 31/12/2026:** revisado contra a matriz abaixo; o usuário decidiu
   que **URL e Data Safety não mudam** (a transferência internacional aos EUA já está declarada na
   política v1.6). A matriz segue como referência do formulário (Audio files →
   Voice or sound recordings: opcional/consentido, não compartilhado, App functionality, em
   trânsito, exclusão até snapshot e explicação pós-snapshot, retenção de áudio ≤ 90 d pós-piloto
   com teto ≤ 180 d do início; Device or other IDs: UID anônimo do Firebase + App Check/Play
   Integrity + dados técnicos/Firebase Installations conforme “Firebase data disclosure”,
   App functionality/segurança, sem background; metadados sanitizados/índices HMAC/tombstones/hashes
   de dedupe até 2 anos pós-piloto, tombstones 2 anos da exclusão, backups/export local com mesma
   retenção; em rejeitados/quarentena expirada o áudio é apagado em 7/30 d e o registro técnico
   anonimizado do lote fica até 2 anos pós-piloto). Na seção de exclusão, explicar: apagar pelo app
   até o snapshot; depois, canal manual por e-mail com `batch_id` apaga o áudio bruto e exclui de
   snapshots futuros, sem desaprender modelo treinado.
3. **Firebase/Play Integrity/faixa interna — feito (31/12/2026):** no projeto Firebase/Google
   Cloud Blaze **`lume-android-assistant`** (região `us-east1`), o provedor **Anonymous** está
   habilitado, o app `com.tiago.lume` tem **3 SHA-256** cadastrados no Firebase/App Check e o
   projeto está vinculado ao Play Integrity API; debug provider só em debug/emulador com debug
   token em secret/allowlist fora do git. **Smoke real no A32 pelo release 0.1.10 via faixa
   interna da Play validado:** lote recebido em quarentena (18 clipes, ZIP 643.418 bytes) no
   bucket `lume-android-assistant-voice-pilot-audio-use1` em `us-east1`, consentimento
   `piloto-2026-12-31-v4`, CC0-1.0, `validated=true`, áudio privado, `config/pilot`
   `enabled=true`/`global_cap=200`/`invite_required=false`/`pilot_started_at=2026-12-28T22:13:12Z`,
   **sem erro de App Check/permissão**. O `release-smoke` com sideload (adb) **não passa no App
   Check** e não deve depender do upload real (usar fake/backend oculto sem configuração).
   `verificar` só o Scheduler `runRetention` observado em execução horária (ADR 0036).
4. **Conferir fatos de infraestrutura:** ao final, cruzar a política v1.6/Data Safety/ADR com
   `tools/voice-pilot-firebase/PRIVACY_FACTS.md` do owner B (bucket sem soft delete/versionamento,
   PITR/backups off, sink de logs excluindo `remoteIp`, logs app 1 dia, Admin Activity Google até
   400 dias, cleanup horário +90 d/+2 anos, Auth users e HMAC destruídos, backups/export local com
   mesma retenção, IP HMAC 48 h, reconciliação com idade mínima >1 h). **Conferido com
   `PRIVACY_FACTS.md` (branch Firebase head `ea3429f`);** manter alinhado se o backend mudar.
5. **Screenshots/descrição:** só atualizar a ficha se o piloto aparecer no build distribuído; nunca
   anunciar dataset/modelo abertos enquanto as pendências de licença (`libritts_r`/`lessac`/RIR) não
   estiverem resolvidas.

## Evidências para declarações da Play Console

- `evidence/foreground-service-microphone/`: vídeo (`lume-fgs-microphone-demo.mp4`), roteiro, scripts de
  gravação/montagem e onde anexar na declaração de serviço em primeiro plano de microfone
  (`FOREGROUND_SERVICE_MICROPHONE`). Veja o [README](evidence/foreground-service-microphone/README.md).
- Piloto de contribuição de voz: matriz e passo manual acima; política v1.6 em
  `docs/legal/privacy-policy.md`/`.html`; evidências de testes/prints em
  `docs/design/crowdsourcing.md` e ADR 0035; fatos de infraestrutura do backend em
  `tools/voice-pilot-firebase/PRIVACY_FACTS.md` (conferido, head `ea3429f`). Política v1.6 no ar
  no mesmo URL, Data Safety mantido por decisão em 31/12/2026 e smoke real no A32/release 0.1.10
  validado ([ADR 0036](../decisions/0036-migracao-us-east1-cota-free.md)).
