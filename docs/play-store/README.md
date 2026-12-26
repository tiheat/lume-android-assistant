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

**Escopo desta entrega:** o app ganhou a página opt-in **Configurações › Sobre › Ajude a melhorar o
“oi, Lume”** (PR A) e a política de privacidade foi para a **v1.3** (PR C, `docs/legal/privacy-policy.html`
regenerado). A linha e a página só aparecem em builds com `VOICE_CONTRIBUTION_URL` configurado;
sem endpoint o recurso fica oculto. O backend/ingestão (PR #104) e os cartões do usuário
(licença/áudio bruto/backend) ainda estão pendentes — **as declarações abaixo são condicionais e
devem ser revistas antes de publicar se os defaults mudarem** (ex.: áudio bruto público ou túnel
Cloudflare, caso em que a Cloudflare pode processar metadados de conexão e atuar como proxy
reverso/TLS; se o túnel for escolhido, atualizar esta matriz/política e avaliar TLS ponta a ponta ou
Tailscale; enquanto o áudio bruto for privado e o ingresso não usar túnel, a Cloudflare não recebe o
conteúdo).

### Textos e screenshots da Play Store

- Enquanto o piloto não estiver disponível no build distribuído, **não anunciar** a contribuição na
  ficha da loja (sem promessa de recurso inexistente). Se o build de teste interno passar a incluir o
  endpoint, avaliar acrescentar uma frase curta ("contribuição de voz opcional em Configurações",
  sem prometer dataset/modelo público) e um screenshot opcional da página de consentimento/opt-in.
- A descrição e a política **não devem afirmar** que nenhum áudio sai do aparelho quando o piloto
  estiver ativo: o áudio do assistente continua indo só ao servidor configurado pelo usuário por
  padrão; a contribuição é um envio separado, opt-in e desligado por padrão.
- Screenshots atuais (01–05) seguem válidos; prints novos da página/hub para avaliar a ficha estão
  em `docs/design/crowdsourcing/prints/` (não são arquivos finais da Play Store).

### Matriz de Data Safety (Play Console → App content → Data safety)

| Categoria na Play | Dado | Coletado? | Compartilhado? | Finalidade | Observações |
| --- | --- | --- | --- | --- | --- |
| **Audio files → Voice or sound recordings** | Clipes da contribuição (5 “oi, Lume” + 5 negativas + ambiente opcional de 3 s; WAV 16 kHz mono) | **Sim, opcional e consentido** (opt-in desligado por padrão; só envia ao tocar em Enviar contribuição, tela aberta, sem background) | **Não** com áudio bruto privado (default). **Muda para Sim** se o usuário escolher dataset público (cartão pendente; atualizar política/consentimento/Data Safety antes) | **App functionality** (melhorar a wake word “oi, Lume” e reduzir falsos disparos) | Em trânsito (HTTPS); o áudio não vai ao Sentry nem a logs; exclusão possível pelo app até o snapshot; depois do snapshot não é possível “desaprender”; rejeitados apagados em até 7 dias, quarentena sem moderação em até 30 dias, **todo áudio** (inclusive quarentena/aprovados/snapshots) removido em até 90 dias após o fim do piloto; o snapshot é congelado nos metadados/índices e não guarda áudio além de 90 dias |
| **Device or other IDs** | `install_id` (UUID v4 aleatório persistente no aparelho) + dados técnicos do manifesto pseudonimizado, sem dados pessoais diretos (nome, e-mail, conta, localização, IP) (modelo do aparelho sanitizado, API Android, versão do app/modelo) | **Sim, opcional e consentido** (somente no manifesto da contribuição enviada) | **Não** com áudio privado (mesma condição de dataset público acima) | **App functionality** e **Security/fraud prevention** (limite de abuso/rate limit e divisão de conjuntos treino/validação/teste) | `install_id` não é conta, publicidade nem ID de hardware; vira anonimizado no DELETE (backend #104) e tombstones ficam sem ele. Após o cleanup pós-piloto ficam por até 2 anos o manifesto sanitizado (sem `install_id`/`session_id`/`device`/`accepted_at`), índices de snapshot com `contributor_id`/`session_key` HMAC (sem IDs crus/device/`accepted_at`), tombstones e hashes de dedupe (tombstones 2 anos da exclusão); backups privados têm a mesma retenção (áudio ≤ 90 dias pós-piloto; metadados até 2 anos) |
| Relatórios técnicos de erro (já existente) | Dados técnicos do app/aparelho, relatórios de erro/Sentry | Sim, builds de release, sem áudio/conteúdo | Não | App functionality / Diagnostics | Sem áudio, incluindo o áudio da contribuição; Sentry não armazena IP |

Notas para o formulário: **criptografia em trânsito = Sim**; **exclusão de dados = Sim** (pelo app
até o snapshot, ou por e-mail com o `batch_id`; explicar a limitação pós-snapshot; áudio removido em
até 90 dias após o fim do piloto); **sem coleta em segundo plano**. O IP é processado
transitoriamente para segurança/limite de abuso e fica fora do lote/manifesto; o Nginx Proxy Manager
fica sem access log (ou retenção curta) e o backend não persiste IP nos metadados. **Cloudflare
(condicional):** a Cloudflare pode processar metadados de conexão e atuar como proxy reverso/TLS;
se o túnel for escolhido, declarar a Cloudflare como provedor de ingresso/terceiro, atualizar a
política/este quadro e avaliar TLS ponta a ponta ou Tailscale; enquanto o áudio bruto for privado e o
ingresso não usar túnel, a Cloudflare não recebe o conteúdo. Se o `install_id` for reclassificado
como escopo “anônimo/pseudônimo”, manter a descrição de UUID aleatório persistente.

### Passo manual pendente no Play Console (registrar no PR/release)

1. **Publicar a política v1.3:** garantir `docs/legal/privacy-policy.html` (gerado de
   `docs/legal/privacy-policy.md` com `python3 docs/legal/build-html.py`) publicado no GitHub Pages
   e conferir a URL `https://tiheat.github.io/lume-android-assistant/legal/privacy-policy.html`.
   Colar/confirmar a URL em **Configurar → Política do app → Política de privacidade** e na ficha da
   loja.
2. **Data safety:** App content → Data safety → revisar e salvar com a matriz acima (Audio files →
   Voice or sound recordings: opcional, não compartilhado com áudio privado, App functionality,
   em trânsito, exclusão até snapshot e áudio removido em até 90 dias após o fim do piloto; Device or
   other IDs: `install_id` + dados técnicos pseudonimizados opcional, App functionality/segurança;
   sem background; metadados sanitizados/índices HMAC/tombstones/hashes de dedupe até 2 anos após o
   fim do piloto, tombstones 2 anos da exclusão). Revisar a seção de exclusão de dados com o texto
   "apagar pelo app antes do snapshot ou solicitar por e-mail; após snapshot/públicação não é
   possível remover de modelo/dataset já publicados".
3. **Cartões pendentes:** se o usuário escolher áudio bruto público, trocar "não compartilhado" por
   "compartilhado" com o destino/link e atualizar a política antes de publicar; se escolher
   Cloudflare Tunnel, declarar Cloudflare como proxy reverso/TLS (pode processar metadados de
   conexão), atualizar política/Data Safety e avaliar TLS ponta a ponta ou Tailscale; enquanto o
   áudio bruto for privado e o ingresso não usar túnel, a Cloudflare não recebe o conteúdo; registrar
   a decisão no ADR 0035 e no PR.
4. **Screenshots/descrição:** só atualizar a ficha se o piloto aparecer no build distribuído; nunca
   anunciar dataset/modelo abertos enquanto as pendências de licença (`libritts_r`/`lessac`/RIR) não
   estiverem resolvidas.

## Evidências para declarações da Play Console

- `evidence/foreground-service-microphone/`: vídeo (`lume-fgs-microphone-demo.mp4`), roteiro, scripts de
  gravação/montagem e onde anexar na declaração de serviço em primeiro plano de microfone
  (`FOREGROUND_SERVICE_MICROPHONE`). Veja o [README](evidence/foreground-service-microphone/README.md).
- Piloto de contribuição de voz: matriz e passo manual acima; política v1.3 em
  `docs/legal/privacy-policy.md`/`.html`; evidências de testes/prints em
  `docs/design/crowdsourcing.md` e ADR 0035. Console pendente (`verificar`).
