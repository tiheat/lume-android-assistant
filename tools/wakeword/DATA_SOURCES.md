# Fontes de dados e vozes — spike microWakeWord "oi lume"

Todas as fontes são públicas e baixadas por `download.py` (revisões do Hugging Face fixadas por
commit). Até o v4, **nenhum dado do usuário** entrou no treino. A partir do v5 entram dados
**privados** do usuário, com consentimento (seção abaixo). Nada do dataset vai para o repositório:
só scripts e este registro.

## Treino (afeta os pesos do modelo)

| Fonte | Uso | Licença | Observação |
| --- | --- | --- | --- |
| [microWakeWord](https://github.com/kahrendt/microWakeWord) `4665173` | código de treino/streaming/quantização | Apache-2.0 | instalado em modo editável |
| [Piper voices](https://huggingface.co/rhasspy/piper-voices) pt_BR `cadu`, `jeff`, `faber` e pt_PT `tugão` | positivos e adversariais TTS | dataset CC0 (MODEL_CARD); `faber`/`tugão` afinados do `hifi_tts_92` (Hi-Fi TTS, CC BY 4.0) | `piper-tts` (GPL-3.0) é só a ferramenta; o áudio gerado não herda a licença |
| Piper pt_BR `edresson` | positivos e adversariais TTS | TTS-Portuguese Corpus, CC BY 4.0 | atribuição: Edresson Casanova |
| Piper multi-locutor `en_US-libritts_r-medium` (904 locutores) e `en_GB-vctk-medium` (109), fonemizadas em pt-BR | positivos/adversariais com muitos pseudo-locutores (sotaque estrangeiro) | LibriTTS-R CC BY 4.0; VCTK CC BY 4.0 (afinada do `hifi_tts_92`, CC BY 4.0) | `libritts_r` foi afinada a partir da voz `lessac` (Blizzard 2013): a base é restrita a pesquisa ([Research Licence Agreement](https://www.cstr.ed.ac.uk/projects/blizzard/2013/lessac_blizzard2013/license.html), sem uso comercial); o Piper não impõe licença extra e não há garantia legal ([piper#271](https://github.com/rhasspy/piper/discussions/271)). **Risco para distribuição pública/comercial**: retreinar sem `libritts_r`/`lessac` |
| [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) + vozes `pf_dora`, `pm_alex`, `pm_santa` (+ mistura com as demais vozes como pseudo-locutores) | positivos e adversariais TTS | Apache-2.0 | fonemização pt-BR via espeak-ng (GPL-3.0, ferramenta) |
| [MLS Portuguese](https://huggingface.co/datasets/facebook/multilingual_librispeech) (24 tarballs do train) | fala negativa pt-BR/pt-PT (audiolivros) | CC BY 4.0 | |
| [FLEURS pt_br](https://huggingface.co/datasets/google/fleurs) train | fala negativa pt-BR e fala de fundo no augment | CC BY 4.0 | |
| [MUSAN](https://www.openslr.org/17/) (noise, music, speech) | ruído/música/fala negativos e fundo no augment | CC BY 4.0 (README: só CC sem cláusula NC ou domínio público dos EUA; alguns arquivos podem ser CC BY-SA, ver `LICENSE` de cada subpasta) | partição 80/10/10 por hash do arquivo |
| [MIT Environmental Impulse Responses](https://huggingface.co/datasets/davidscripka/MIT_environmental_impulse_responses) (Traer & McDermott 2016) | reverberação (RIR) | CC BY 4.0 só por fontes secundárias (Silicon Labs MLTK `mit_ir_survey`, mirror `hashdoa`); página oficial do McDermott Lab omissa (só citação) e card do HF "unknown" | atribuir/citar o paper; para distribuição pública, trocar por RIR sintética (pyroomacoustics, MIT) ou fonte com licença explícita |

Negativos difíceis TTS do v5 (`hard`, `gen_v5.sh`): 12.000 clipes de treino e 600 de validação
(Piper, Piper multi-locutor e Kokoro) mais 800 de teste com o `say` do macOS, gerados de
`HARD_NEGATIVE` do `gen_tts.py` (pares mínimos em torno de "lume"/"volume", "oi, Luma", "oi, Lula"…;
"oi, lumi" fica como positivo). As vozes/licenças são as mesmas das linhas acima.

## Privados do usuário (v5, issue #91) — uso pessoal, não redistribuível

Mídia e voz do próprio usuário, usadas **só para treinar/avaliar o modelo de voz dele**, em
`$WW_DATA` (fora do git). Não redistribuir o áudio. Um modelo treinado com isto é para o app
pessoal; se um dia for publicado/distribuído (sobretudo comercialmente), rever as implicações de
direitos da mídia (filmes/séries/TV) e trocar por fontes permissivas.

| Fonte | Como foi obtida | Volume | Uso |
| --- | --- | --- | --- |
| Biblioteca do **Jellyfin** do usuário (Home Assistant): filmes e séries com áudio pt-BR/pt, inglês e japonês | `ha_media_probe.sh` (lista faixas; `HA_HOST`/`JELLYFIN_CONTAINER`/`JELLYFIN_MEDIA_DIRS` em `$WW_DATA/ha.env`, fora do git) + `ha_media_extract.py` (trechos de 6 min sorteados com seed 91; plano de títulos/faixas em `$WW_DATA/ha_media/plan.tsv`, fora do git; `jellyfin-ffmpeg` no container via SSH, WAV 16 kHz mono pela saída padrão, nada gravado no HA) | treino: 29 trechos (~2,9 h; 18 pt, 6 en, 5 ja); teste held-out: 8 trechos (~48 min; títulos **disjuntos**) | fala/TV negativa longa, fundo do augment e mineração de hard negatives (só treino); teste só avaliação |
| **Dispatcharr** do usuário (Home Assistant): canais de TV ao vivo pt-BR | `ha_tv_record.sh` (ffmpeg no container do Dispatcharr pelo proxy interno, 5 min por canal; `HA_HOST`/`DISPATCHARR_CONTAINER`/`DISPATCHARR_M3U_URL` em `$WW_DATA/ha.env` e canais em `$WW_DATA/ha_tv/channels.tsv`, fora do git) | treino: 3 canais (~15 min); teste held-out: 1 canal (5 min; 2 outros falharam na gravação) | idem |
| Voz real do usuário no **A32** (`real/20261226-0931`, coleta guiada do ADR 0027) | `a32_collect.sh` (modo `collect=1` do app; exige `ANDROID_SERIAL` no ambiente) + `real_prepare.py` | treino: 68 "oi, lume" (p1, p3, p4 sem os bipes 1 e 10, p5), 20 "hey jarvis" (j1, j6), 8 min de fala/TV (inícios de n1/n3); **teste held-out**: p2 (1 m), p6 (TV), j2, n2 inteira, finais de n1/n3 | positivos/negativos reais de treino; teste sem vazamento |
| 20 falas do gravador do celular (`real/20261226-voz-manual`) | gravador do A32, convertido com ffmpeg | 10 perto + 10 a ~1 m | **só teste externo** |

Os identificadores pessoais usados para produzir estes dados (serial do aparelho, host/containers/
URLs internos, nomes de canais e títulos, plano de extração) **não estão no repositório**: ficam em
`$WW_DATA/private_sources.md`, `$WW_DATA/ha.env`, `$WW_DATA/ha_media/plan.tsv` e
`$WW_DATA/ha_tv/channels.tsv` (fora do git). Os scripts leem essa configuração do ambiente/arquivos
privados e não têm valores pessoais embutidos.

## Só avaliação (não entra nos pesos, não é distribuído)

| Fonte | Uso | Licença |
| --- | --- | --- |
| Vozes pt_BR do `say` do macOS (Luciana, Eddy, Flo, Reed, Rocko, Sandy, Shelley, Grandma, Grandpa) | positivos, adversariais e negativos difíceis (`hard`) de teste de um motor que o modelo nunca viu | licença do macOS; uso local de avaliação |
| MLS-pt dev/test, FLEURS-pt dev/test | fala negativa de validação/teste (locutores disjuntos do treino) | CC BY 4.0 |
| `dinner_party_eval` de [kahrendt/microwakeword](https://huggingface.co/datasets/kahrendt/microwakeword) | FA/h comparável aos números oficiais do microWakeWord | CC BY-NC 4.0 (por isso só avaliação) |
| Modelos de referência: openWakeWord v0.5.1 `hey_jarvis_v0.1` e microWakeWord `hey_jarvis` v2 | baseline | CC BY-NC-SA 4.0 e Apache-2.0 |

## Piloto de crowdsourcing (v6e, issue #75, ADR 0035) — condicional, dados ainda não coletados

O piloto opt-in de voz “oi, Lume” (PR A/PR C no PR #103; backend no branch/PR Firebase
`openchamber/crowdsourcing-75-firebase`, `tools/voice-pilot-firebase/`) **ainda não tem lotes reais
coletados nem dados no repositório**. O que for coletado seguirá este registro:

- **Decisões fechadas (28/12/2026):** licença **CC0 1.0** nos lotes aceitos, **áudio bruto privado e
  não publicado**, backend **Firebase Blaze** (Auth anônimo + App Check/Play Integrity + Cloud
  Storage + Cloud Functions + Cloud Firestore + Cloud Logging, região **`us-east1`**, com
  billing/cartão do Google Cloud cientes). Publicação futura de derivados (dataset/modelo) é
  condicional e não prometida; a base de treino do v3 ainda tem pendências de licença
  (`libritts_r`/`lessac` restrito a pesquisa; RIR do MIT só por fontes secundárias) a resolver antes
  de qualquer distribuição pública/comercial. Projeto Firebase **`lume-android-assistant`** (Blaze
  ativo); backend no branch/PR draft #105 (head `ea3429f`); PR #104 (endpoint próprio/NPM) foi
  fechado como superado.
- **Consentimento e subprocessador:** consentimento versionado `piloto-2026-12-31-v4` (os aceites
  anteriores v2, `piloto-2026-12-28-v2`, e v1, `piloto-2026-12-26-v1`, não valem), opt-in desligado por padrão, só a própria voz (18+),
  sem terceiros; **Google LLC (Firebase/Google Cloud/Play Integrity) como subprocessador/operador**
  para Auth anônimo (UID persistente pseudônimo/HMAC no servidor), App Check/Play Integrity, Storage,
  Functions, Firestore e Logging; áudio/metadados em `us-east1` (Estados Unidos) e transferência internacional aos EUA (LGPD, art. 33)
  internacional inerente aos serviços globais do Google (termos/SCCs do Google Cloud). Política
  **v1.6** + `.html` em `docs/legal/privacy-policy.md`/`.html`; Data Safety em
  `docs/play-store/README.md` e ADR 0035 §13.
- **Manifesto técnico pseudonimizado, sem dados diretos de identidade no arquivo (nome, e-mail,
  conta, localização, IP):** ZIP com 18 clipes obrigatórios (5 “oi, Lume” e 13 frases parecidas hard-negative) + ambiente opcional (WAV PCM16 16 kHz
  mono) e `manifest.json` com UUIDs aleatórios `batch_id`/`session_id`/`install_id` (`install_id`
  persistente no aparelho, usado para rate limit e splits), versão do app/modelo, modelo do aparelho
  (sanitizado) e API Android, consentimento (versão/data) e métricas/hashes; sem nome/e-mail/conta/
  localização/IP/IDs de hardware. O servidor recalcula métricas/VAD/hash conforme
  `ContributionAnalyzer.kt`. O UID anônimo persistente do Firebase Auth é identificador pseudônimo
  ligado aos lotes; o servidor guarda só HMAC (`contributor_id`/`owner_hmac`), nunca o UID cru nos
  metadados/export, e o UID não entra no manifesto.
- **Splits (v6e):** por contribuidor (`contributor_id` = HMAC do UID) + aparelho + sessão
  (`session_key` = HMAC do `session_id`), com held-out de contribuidores/sessões congelado nos
  metadados/índices do snapshot; nunca dividir clipes da mesma contribuição entre treino/validação/
  teste. Snapshot imutável gerado só de lotes aprovados, fora do git (ex.:
  `~/.cache/lume-wakeword/crowd/<snapshot_id>/` no export local privado e derivados no backend), com
  proveniência (hashes/contagens), sem áudio no repositório/PR/issue.
- **Retenção e exclusão (Firebase/Google Cloud):** recepção incompleta 24 h; o **áudio** de
  rejeitados é apagado em até 7 dias e o de quarentena sem moderação concluída em até 30 dias
  (nesses dois casos permanece até +2 anos pós-piloto só o registro técnico anonimizado do lote:
  `batch_id`, `zip_sha256`/`clip_hashes`, datas, `consent.version`/`license`, `reason` e
  `delete_token_hash`, sem áudio/IDs crus/HMACs/aparelho/API); **todo áudio** (inclusive
  quarentena, aprovados e snapshots) removido em até **90 dias após o fim do piloto**, com teto de
  duração do piloto de 90 dias (áudio ≤ 180 dias desde o início); o snapshot é congelado nos
  metadados/índices, sem guardar áudio além de 90 dias. Em +90 dias pós-fim, as contas anônimas do
  Auth são apagadas e o segredo HMAC que liga o UID é destruído/rotacionado. Após o cleanup,
  `manifests/<batch_id>.json` é o manifesto sanitizado já na validação (`install_id`/`session_id`
  substituídos por `install_key`/`session_key` em HMAC; sem `device`/`accepted_at`; mantém
  `batch_id`, `app`/`wake_model`, `capture`, `clips`/`ambient`, métricas/hashes e
  `consent.version`/`license`; na purga de +90 d os HMACs de install/session saem do manifesto); `snapshots/*/index.json` tem `contributor_id`/`session_key` HMAC,
  `batch_id`, `split`, `received_at`, `app`/`wake_model`/`capture`, `clips`/`ambient` (métricas/
  hashes) e `consent.version`/`license`, sem IDs crus/device/`accepted_at`; manifestos sanitizados,
  índices, tombstones e hashes de dedupe ficam até 2 anos após o fim do piloto (tombstones por 2 anos
  da exclusão) e são removidos pelo cleanup; backups privados e export local têm a mesma retenção
  (áudio ≤ 90 d pós-piloto; metadados até 2 anos). Cloud Storage sem soft delete (retenção 0)/versionamento,
  Firestore sem PITR/backups agendados/backup de áudio, logs de aplicação em bucket com retenção de
  **1 dia** e sem corpo/áudio/token/URL/convite, logs de requisição com `remoteIp` excluídos do
  sink `_Default`, Data Access audit logs não habilitados; Admin Activity/internos do Google seguem
  os prazos do provedor (até 400 dias para Admin Activity). IP de rate limit só em HMAC temporário
  (validade 48 h). Conferido com `tools/voice-pilot-firebase/PRIVACY_FACTS.md` (branch Firebase head `ea3429f`).
  `deleteContribution` pelo app (batch_id + token) antes do snapshot apaga o
  áudio e anonimiza `install_id`/`session_id`/`device_model`/`android_api`/`owner_hmac` mantendo
  `batch_id`, token hash, hashes e timestamps; depois do snapshot o app devolve `SNAPSHOTTED` e o
  canal manual de privacidade (e-mail com `batch_id`) apaga o áudio bruto na nuvem/export local e
  exclui de snapshots futuros, sem “desaprendizado” de modelo treinado. IP fica fora do lote e em
  texto puro (só hash temporário para rate limit; Google processa metadados de conexão).
- **Uso:** treino/avaliação do v6e (positivos reais + negativas “lume”, “o lume”, “ei, lume”,
  “volume”, “o volume”, “oi, Luma”, “oi, Lula”, “oi, Lucas”, “oi, Luana”, “oi, ilumina”, “liga a
  luz”, “apaga a luz”, “oi, tudo bem” de várias vozes/aparelhos/sessões) no mesmo protocolo do ADR 0027.
  Scripts em `tools/voice-pilot-firebase/` (branch/PR Firebase), dados, snapshots e export local
  fora do git; `tools/voice-pilot/` (PR #104) fica como referência histórica de validação.

## Descartado de propósito

- Features negativas pré-geradas do microWakeWord (`speech`, `dinner_party`, `no_speech`, HF
  `kahrendt/microwakeword`): **CC BY-NC 4.0**. Usá-las tornaria o modelo não comercial, que é
  exatamente o problema do openWakeWord que a opção B quer evitar.
- AudioSet/FMA/WHAM!/FSD50K do notebook oficial: licenças mistas (inclui NC); o próprio notebook
  avisa que modelos treinados com elas são só para uso pessoal não comercial.
- Common Voice: CC0, mas a distribuição saiu do Hugging Face; fica como candidato para uma rodada
  futura (mais locutores pt-BR reais).

## Modelo distribuído no app (v3, issue #90)

O run v3 (treinado só com as fontes de **Treino** acima, sem dados do usuário) vai no APK como
`oi_lume_v3.tflite`, Apache-2.0, com as atribuições CC BY 4.0 em
`app/src/main/assets/licenses/MicroWakeWord-oi-lume-NOTICE.txt`. Pendências antes de distribuição
pública/comercial (o app é privado, teste interno): a base `lessac` da voz `libritts_r` é de uso só
em pesquisa (retreinar sem ela) e as RIR do MIT têm CC BY 4.0 apenas por fontes secundárias (usar RIR
sintética ou fonte com licença explícita). Os fixtures de teste do app (`app/src/androidTest/assets/wake/`) são clipes
Kokoro do split de validação, nunca usados no treino.
