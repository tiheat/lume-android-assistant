# Crowdsourcing de voz "oi, lume": página em Configurações

> **Status:** implementado no app (PR A, issue [#75](https://github.com/tiheat/lume-android-assistant/issues/75),
> [ADR 0035](../decisions/0035-crowdsourcing-voz-oi-lume.md)); backend/ingestão (PR B), política/Data
> Safety/Play Store (PR C + lead Lume) e validação em aparelho pendentes.

A página **Ajude a melhorar o “oi, lume”** fica em **Configurações** (`SettingsPage.CONTRIBUTE`,
grupo **Lume** no hub, abaixo de Celular e app). A tela principal continua **sem nenhum controle**
de escuta ou de contribuição (ADR 0034). Só tokens e componentes do Design System; nenhum componente
ou baseline novo no guardrail.

## Fluxo e estados

1. **Desligado (padrão).** Cartão com explicação, privacidade resumida e switch **Participar do
   piloto de voz** (`opt_in=false`). Nada é gravado nem enviado. A linha do hub mostra o selo
   *Desligado*.
2. **Ligado sem consentimento atual.** Cartão **Consentimento** com versão
   (`piloto-2026-12-26-v1`), texto completo sem PII, resumo de licença (`CC0-1.0`) e áudio bruto
   privado, checkbox “Li e aceito contribuir com a minha voz” e botão **Aceitar e continuar**
   (desabilitado até marcar). O texto do consentimento pode ser revisado pelo lead Lume no PR C;
   os defaults de licença/áudio estão centralizados em `ContributionPolicy` (`ContributionModels.kt`).
   No hub: selo *Consentimento pendente*.
3. **Pronto (consentimento aceito).** Switch **Enviar só no Wi-Fi** (padrão ligado), aviso quando o
   endpoint do build não está configurado (`BuildConfig.VOICE_CONTRIBUTION_URL` vazio), cartão de
   introdução com **Começar sessão**. Selo *Pronto* no hub.
4. **Sessão guiada (11 passos, ~30–45 s).**
   - 3× “oi, lume” perto (~30 cm) → 2× “oi, lume” a ~1 m → 5 negativas (“lume”, “volume”,
     “oi, Luma”, “oi, tudo bem”, “liga a luz”) → ambiente/TV de 3 s **opcional** (pode pular).
     IDs canônicos do manifesto (ADR 0035 §6/§7): `p1_near`, `p2_near`, `p3_near` (`near`),
     `p4_meter`, `p5_meter` (`one_meter`), `n1_lume`, `n2_volume`, `n3_luma`, `n4_tudobem`,
     `n5_ligaluz` (`near`) e `ambient` (campo `ambient`, opcional).
   - Cada clipe: instrução, aviso “só a sua voz (18+)”, medidor de nível, **Gravar** / **Parar**
     (auto-stop em 5 s para frases e 3,5 s para ambiente), validação local imediata.
   - Validação local (energia/clipping/VAD por quadros de 20 ms, sem rede): duração
     (0,3–5 s frases; 2,5–3,5 s ambiente), silêncio/muito baixo (pico < −40 dBFS ou RMS < −50),
     clipping ≥ 1% de amostras, fala ausente/curta (< 200 ms) e fala predominante no ambiente.
     Rejeição mostra o motivo e mantém o passo para **Gravar** de novo. O servidor recalcula
     métricas, VAD e hash exatamente com o mesmo algoritmo de `ContributionAnalyzer.kt` (ADR 0035
     §7: quadros de 20 ms, piso de 10%, clipping `>= 32112`, fala `db > -40` e ambiente com
     `vad*100 > duração*80`).
5. **Revisão do clipe.** **Ouvir**/Parar (reprodução local do PCM), **Usar**, **Gravar de novo**
   (descarta e repete o mesmo passo) e **Pular** no ambiente. Captura pelo mesmo `AudioCapture`
   (`AudioRecord` 16 kHz mono, fonte `VOICE_RECOGNITION`) da wake word; microfone só com a tela
   aberta, sem serviço em primeiro plano novo.
6. **Revisão final.** Lista dos 10 clipes obrigatórios (+ ambiente, se gravado), com **Ouvir**,
   **Regravar** (volta ao passo) e **Apagar** só no ambiente opcional; se o ambiente foi pulado,
   oferece **Gravar ambiente**. **Enviar contribuição** só habilita com os 10 obrigatórios e o
   ambiente resolvido (gravado ou pulado). **Descartar sessão** pede confirmação; durante a gravação,
   **Cancelar sessão** também.
7. **Envio (primeiro plano apenas).** Um ZIP (`manifest.json` + `clips/*.wav` PCM16 16 kHz mono;
   ≤ 8 MB) por contribuição, `POST HTTPS` anônimo (sem chave/segredo), barra de progresso e
   **Cancelar envio** (aborta e preserva o rascunho). Sem Wi-Fi com a opção ligada: bloqueia com
   aviso; com a opção desligada e sem Wi-Fi: diálogo “Enviar usando dados móveis?”. Erro de rede/servidor
   mantém a revisão; sucesso mostra “Contribuição enviada.”, limpa os clipes e guarda o recibo. O
   manifesto usa apenas enums, UUIDs aleatórios, versão/modelo, aparelho/API e métricas dos clipes
   (sem nome, e-mail, conta, localização, IDs de hardware, IP ou texto livre). Nada de áudio em log
   ou Sentry.
8. **Contribuições enviadas.** Lista de recibos locais (`submittedAt`, 8 primeiros caracteres do
   lote) com **Apagar contribuição** → diálogo **Apagar esta contribuição?** → `DELETE` com o token
   do recibo. `409` (já em snapshot) avisa que não é possível “desaprender” do dataset/modelo e
   mantém o recibo. Os recibos ficam disponíveis mesmo com o opt-in desligado.
9. **Desligar o opt-in.** Revoga o consentimento (limpa versão/data), descarta rascunho/gravação/
   reprodução e mantém os recibos e os lotes já enviados. Selo *Desligado*.

O rascunho da sessão vive no `SettingsViewModel` (sobrevive à rotação e a erro/cancelamento de
envio). Persistir clipes em `filesDir/contribute/draft` para sobreviver à morte do processo não foi
implementado nesta entrega (pendência `verificar` no ADR 0035).

## Componentes e dados

- Tudo na página usa `LumeCard`, `LumeSwitchRow`, `LumeButton`, `LumeTextAction`, `LumeNotice`,
  `LumeProgressBar`, `LumeConfirmDialog`, `LumeSettingsSection`, `LumeText`/`LumeRichText`, ícones
  `LumeIcons` e tokens `AppTheme`; nenhum token cru fora de `ui/designsystem`.
- Hub: linha com `LumeIcons.Sparkle`, resumo e selo (`Desligado`, `Consentimento pendente`,
  `Pronto`, `Enviando…`, `Enviado`) a partir de `SettingsHubStatus`.
- Persistência: `ContributionPreferencesRepository` no mesmo DataStore de Configurações
  (`contribution_opt_in`, `contribution_consent_version`, `contribution_consent_accepted_at`,
  `contribution_wifi_only`, `contribution_install_id`, `contribution_receipts`), sem PII; `install_id`
  é UUID v4 aleatório local. `allowBackup=false` já cobre o backup.
- Rede: `ContributionUploader` (OkHttp, timeouts 10/30 s, sem redirects, sem log de corpo, HTTPS em
  release), endpoint `BuildConfig.VOICE_CONTRIBUTION_URL` configurado por
  `-PvoiceContributionUrl=...` ou `VOICE_CONTRIBUTION_URL`; vazio = recurso indisponível. Injetável
  em testes/previews (`TestHooks.contributionUploader` / `ContributionBackend` fake).
- Testes: `ContributionScriptTest`, `ContributionAnalyzerTest`, `ContributionManifestTest`,
  `ContributionZipTest`, `ContributionUploaderTest`, `ContributionPreferencesTest`,
  `VoiceContributionViewModelTest` (JVM) e `VoiceContributionDeviceTest` (U-21, `@Full`, backend fake).

## Previews e prints

Shots no `LumePreviewCatalog` (`settings-contribute-off`, `-consent`, `-capture`, `-review`,
`-sent`; `@Preview` em Creme claro e Maré escuro). Prints gerados no emulador API 37
(`DesignPreviewActivity`, 1080×2400) em [`crowdsourcing/prints/`](crowdsourcing/prints/).

| Tela | Creme claro | Maré escuro |
| --- | --- | --- |
| Desligado (opt-in off) | ![](crowdsourcing/prints/settings-contribute-off-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-off-mare-escuro.webp) |
| Consentimento | ![](crowdsourcing/prints/settings-contribute-consent-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-consent-mare-escuro.webp) |
| Gravando (passo 3/10) | ![](crowdsourcing/prints/settings-contribute-capture-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-capture-mare-escuro.webp) |
| Revisão final | ![](crowdsourcing/prints/settings-contribute-review-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-review-mare-escuro.webp) |
| Enviado + recibo | ![](crowdsourcing/prints/settings-contribute-sent-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-sent-mare-escuro.webp) |

## Pendências (fora do PR A)

- Backend/ingestão (PR B) e deploy no HA/NPM; decisão de ingresso externo (Tailscale × Cloudflare
  Tunnel) e cartões de licença/áudio/consentimento do usuário.
- Política de privacidade v1.3 + `.html`, Data Safety e textos/screenshots da Play Store (PR C com o
  lead Lume); data safety atual ainda declara que o app não coleta áudio.
- Validação em aparelho (A32) dos limiares locais, do microfone real e do fluxo completo; no
  emulador API 37 o teste U-21 passou.
