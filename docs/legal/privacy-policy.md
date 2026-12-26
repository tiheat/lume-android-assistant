# Política de Privacidade do Lume - Android Assistant

**Versão 1.3 · Vigência e última atualização: 26 de dezembro de 2026** (1.3: piloto opt-in de contribuição de voz “oi, Lume”; detalhes na seção 7 e declaração correspondente na Play Store)

Esta política explica quais dados o aplicativo **Lume - Android Assistant** ("Lume", "app"; identificador `com.tiago.lume`) trata, para quê, para onde eles vão e quais são os seus direitos, conforme a Lei Geral de Proteção de Dados (LGPD, Lei nº 13.709/2018). Ela descreve o que o app faz **hoje**; se isso mudar, esta política é atualizada (seção 14).

## 1. Resumo

- O Lume é um assistente de voz: você diz "oi, Lume", fala um pedido em português e ouve a resposta de um modelo de linguagem (LLM).
- **O Lume não tem servidor próprio nem IA hospedada pelo desenvolvedor para as conversas.** Quem escolhe o servidor de IA é você, informando a URL do seu servidor LiteLLM (ou outro servidor compatível com a API da OpenAI) nas Configurações.
- **O desenvolvedor não recebe o conteúdo das suas conversas, o áudio usado para falar com o assistente nem as suas configurações.** A exceção é a **contribuição de voz voluntária do piloto “oi, Lume”** (seção 7): se você ativar essa opção, gravar a sessão e tocar em **Enviar contribuição**, os clipes e um manifesto técnico pseudonimizado, sem dados pessoais diretos (nome, e-mail, conta, localização, IP), são enviados ao servidor de contribuição do desenvolvedor. A opção vem **desligada por padrão**, não grava nem envia em segundo plano e pode ser desligada a qualquer momento.
- Não há conta, cadastro, anúncios, analytics próprio nem venda ou compartilhamento de dados para marketing.
- A detecção da palavra de ativação e a detecção de fala acontecem no aparelho. A transcrição também acontece no aparelho por padrão; enviar o áudio do comando ao seu servidor é uma opção que você liga.
- Nos builds de release, o app envia **relatórios técnicos de erros** ao Sentry (seção 6), sem dados pessoais intencionais e nunca com áudio (incluindo o áudio da contribuição de voz), transcrição, prompt, histórico ou configurações.

## 2. Quem é o responsável (controlador)

O Lume é um projeto pessoal, de código aberto, mantido por **Tiago Almeida Santos** ([github.com/tiheat](https://github.com/tiheat/lume-android-assistant)).

- Responsável pelo tratamento: **Tiago Almeida Santos**
- Contato para privacidade e exercício de direitos: **[home.assistant@tieuil.com.br](mailto:home.assistant@tieuil.com.br)**

Para as conversas, quem opera o servidor LiteLLM que você configurou é o responsável por aquele tratamento (seção 5). Para o piloto de contribuição de voz, o desenvolvedor é o controlador do servidor de contribuição (seção 7).

## 3. Quais dados são tratados

| Dado | Onde é tratado | Observação |
| --- | --- | --- |
| **Áudio do microfone (escuta normal)** | No aparelho | O microfone é usado para detectar "oi, Lume" (wake word, modelo dentro do app), recortar o seu comando (detecção de fala, VAD) e, por padrão, transcrevê-lo (Whisper no aparelho). Durante a escuta normal, o áudio ambiente **não é gravado em arquivo nem enviado**. A contribuição de voz é um fluxo separado e opt-in (seção 7). |
| **Áudio do comando (opcional)** | Enviado ao **seu** servidor | Só se você escolher **Transcrição da fala → LiteLLM** nas Configurações: o áudio de cada comando, depois da palavra de ativação, vai ao endpoint `/v1/audio/transcriptions` da URL que você configurou. |
| **Contribuição de voz (opcional, piloto “oi, Lume”)** | Enviado ao **servidor de contribuição do desenvolvedor** | Só se você ativar o opt-in, aceitar o consentimento versionado, gravar a sessão e tocar em **Enviar contribuição** (tela aberta; sem gravação ou envio em segundo plano). Vão um arquivo ZIP com até 10 clipes obrigatórios + 1 clipe de ambiente opcional (16 kHz mono) e um manifesto técnico pseudonimizado, sem dados pessoais diretos (nome, e-mail, conta, localização, IP) (seção 7). |
| **Texto do comando e da conversa** | Enviado ao **seu** servidor | O texto transcrito ou digitado, o prompt de sistema e até as últimas 10 trocas da conversa vão ao endpoint de chat do servidor que você configurou, para gerar a resposta. |
| **Texto das respostas (opcional)** | Enviado ao **seu** servidor | Só se você escolher a voz do LiteLLM: o texto de cada resposta vai ao endpoint `/v1/audio/speech` para gerar a fala. Por padrão a resposta é falada pelo motor de voz do Android, no aparelho. |
| **Configurações e recibos da contribuição** | No aparelho | URL base, modelo, prompt de sistema, voz, transcrição, tema, modo "Sempre ouvindo", opt-in/consentimento da contribuição, preferência Wi-Fi-only, `install_id` (UUID aleatório persistente), `batch_id`/token de exclusão/data dos lotes enviados e demais preferências ficam no armazenamento do app. A **API key é cifrada** com uma chave guardada no Android Keystore e não é guardada em texto puro. |
| **Histórico da conversa** | Só na memória do app | Não é gravado no armazenamento. A tela guarda até 100 mensagens e o app envia ao LLM as últimas 10 trocas. O botão **Limpar** zera tudo, e fechar o app também. |
| **Modelos de reconhecimento** | No aparelho | Na primeira escuta o app baixa, por HTTPS, modelos de voz (Whisper tiny e Silero VAD) de GitHub e Hugging Face; o modelo da wake word já vem dentro do app. Esses sites podem ver o endereço IP do aparelho na requisição de download, conforme as próprias políticas. Os modelos ficam no armazenamento do app. |
| **Relatórios técnicos de erro** | Enviados ao **Sentry** (builds de release) | Ver a seção 6. |

O app **não** acessa localização, contatos, calendário, fotos, arquivos pessoais nem identificadores de publicidade. O app desativa o backup do Android (`allowBackup=false`); as configurações e os dados locais da contribuição não são copiados para a nuvem do Google.

## 4. Permissões do Android e finalidades

| Permissão | Para que serve |
| --- | --- |
| Microfone (`RECORD_AUDIO`) | Ouvir a palavra de ativação, o seu comando de voz e, só quando você iniciar a sessão opt-in, gravar os clipes da contribuição de voz. |
| Serviço em primeiro plano de microfone (`FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_MICROPHONE`) | Manter o modo **Sempre ouvindo** funcionando com a tela apagada. O Android mostra uma notificação enquanto o microfone está em uso. É opcional e você liga e desliga em Configurações › Sistema e permissões. A contribuição de voz não usa serviço em primeiro plano nem grava com o app em segundo plano. |
| Notificações (`POST_NOTIFICATIONS`) | Mostrar a notificação do modo Sempre ouvindo (com o botão Parar) e o painel da palavra de ativação. |
| Internet (`INTERNET`) e estado da rede (`ACCESS_NETWORK_STATE`) | Falar com o servidor que você configurou, baixar os modelos, enviar relatórios de erro e, no piloto opt-in, enviar a contribuição de voz quando você tocar em **Enviar contribuição** (com a opção de enviar só no Wi-Fi); saber se a rede é paga/limitada antes de baixar modelos. |
| Rede local (`ACCESS_LOCAL_NETWORK`, Android 17) | Conectar ao seu servidor na rede da sua casa (por exemplo `192.168.x.x` ou `.local`). É pedida apenas quando a URL configurada é da rede local. |
| `WAKE_LOCK`, `RECEIVE_BOOT_COMPLETED`, `REQUEST_IGNORE_BATTERY_OPTIMIZATIONS` | Manter a escuta ativa com a tela apagada, restaurá-la depois de reiniciar o aparelho e pedir isenção da otimização de bateria. |
| `USE_FULL_SCREEN_INTENT`, `SYSTEM_ALERT_WINDOW` (opcional), `TURN_SCREEN_ON` | Abrir o painel do assistente quando a palavra de ativação é dita, inclusive com o aparelho bloqueado. |

O app consulta se existe um motor de síntese de voz instalado (declaração `queries` para `TTS_SERVICE`) apenas para falar as respostas. Se você definir o Lume como **assistente digital** do Android, ele **não** lê o conteúdo da tela nem tira capturas de tela.

## 5. Para onde os dados vão

1. **O servidor LLM que você configurou.** O Lume envia texto (e, se você optar, áudio) para a URL base informada por você, normalmente um servidor LiteLLM na sua casa ou acessado por VPN (como Tailscale), ou um servidor remoto. **Esse servidor não é operado pelo Lume nem pelo desenvolvedor.** Ele pode encaminhar o conteúdo ao provedor do modelo (por exemplo, OpenAI) conforme a sua configuração. A política de privacidade e a retenção desse servidor e do provedor do modelo se aplicam, e a escolha e a responsabilidade por eles são suas.
2. **O servidor de contribuição do Lume (piloto opt-in, seção 7).** Operado pelo desenvolvedor, recebe somente os lotes que você envia manualmente com o consentimento aceito; fica em área privada do servidor do projeto e é acessado por HTTPS sem conta. O endereço IP da conexão é processado apenas para segurança e limite de abuso, não entra no lote ou no manifesto e não é associado ao conteúdo; o registro de acesso do proxy reverso fica desativado ou com retenção curta (ver seção 7). Caso o ingresso externo do piloto use um túnel Cloudflare, a Cloudflare pode processar metadados de conexão e atuar como proxy reverso/TLS; se o túnel for escolhido, esta política e a declaração de Data Safety serão atualizadas e será avaliado usar TLS ponta a ponta ou Tailscale. Enquanto o áudio bruto for privado e o ingresso não usar túnel, a Cloudflare não recebe o conteúdo.
3. **Sentry** (relatórios técnicos de erro, builds de release), operado por Functional Software, Inc. (Sentry). Política: <https://sentry.io/privacy/>.
4. **Sites de download de modelos** (GitHub, Hugging Face), apenas ao baixar os modelos.
5. **Google Play**, na distribuição do app, conforme a política do Google. O Lume não recebe dados pessoais seus pela Play Store além do que o Google disponibiliza ao desenvolvedor (por exemplo, relatórios agregados e de falhas, se você os permitir).

**Segurança em trânsito:** nos builds de release, o app **só aceita conexões HTTPS** (tráfego em texto puro é bloqueado pelo sistema e recusado pelo app). Redirecionamentos que trocariam `https` por `http` não são seguidos. Conexões `http://` existem apenas em builds de desenvolvimento (debug), que não são distribuídos aos usuários.

O desenvolvedor **não vende** dados pessoais, não os usa para publicidade e não os compartilha com terceiros além do descrito nesta seção.

## 6. Monitoramento de erros (Sentry)

Nos builds de release o app usa o Sentry para que o desenvolvedor saiba quando ele trava ou fica lento. Isso cobre:

- erros e travamentos (crashes) do app e de bibliotecas nativas;
- ANR (app não responde);
- sessões de uso (início, fim e se houve travamento), para medir a proporção de sessões sem falhas;
- tracing de desempenho de eventos automáticos, como a abertura do app e das telas, com amostragem de 10% (0,1) em release;
- tracing das etapas de cada interação com o assistente (detecção, captura da fala, transcrição, pedido ao LLM, ferramentas, confirmação por voz e fala), sem amostragem, **apenas com tempos, contagens e códigos fixos** (por exemplo: duração, motor de transcrição do aparelho ou do servidor, "resposta concluída", "erro HTTP 5xx", categoria de risco da ferramenta), nunca com o conteúdo;
- logs técnicos e avisos de erros tratados, apenas os escritos explicitamente pelo desenvolvedor para diagnóstico, com mensagens e atributos fixos (sem a mensagem original do erro).

Além disso:

- **Não** há Session Replay (gravação de sessão), capturas de tela nem hierarquia de views.
- **Nunca** são enviados áudio (incluindo os clipes da contribuição de voz), transcrição, comando, prompt, histórico, respostas do LLM, nomes ou argumentos de ferramentas, API key, URL do seu servidor, nome de modelo nem qualquer conteúdo das Configurações. O módulo de contribuição também não grava áudio em logs do aparelho.
- O app limpa antes do envio URLs, tokens, chaves, endereços IP, nomes de host e e-mails que apareçam em mensagens de erro, e não inclui nome do aparelho, cookies nem cabeçalhos de requisição.
- O Sentry recebe um **identificador aleatório de instalação** (que não é o seu nome, e-mail nem identificador de publicidade) e dados técnicos do aparelho e do app: modelo, versão do Android, versão do app, estado de memória e bateria, idioma e a pilha de execução do erro. O projeto no Sentry está configurado para **não armazenar endereços IP**; ainda assim, como em qualquer conexão de internet, o Sentry pode processar metadados de conexão (como IP e User-Agent) na recepção, conforme a política dele.
- Builds de desenvolvimento e de teste automatizado não enviam relatórios.

## 7. Contribuição de voz opcional (piloto “oi, Lume”)

Esta seção se aplica somente ao piloto de contribuição de voz, disponível apenas em builds com o endpoint configurado em **Configurações › Sobre › Ajude a melhorar o “oi, Lume”** (sem endpoint, a página e a linha não aparecem). É uma contribuição **voluntária**, com opt-in desligado por padrão, consentimento versionado (`piloto-2026-12-26-v1`) e possibilidade de revogação.

- **Como funciona:** você liga o opt-in, lê e aceita o consentimento, inicia a sessão guiada (~30–45 s; 5 “oi, Lume” — 3 perto e 2 a ~1 m —, 5 frases parecidas e um ambiente opcional de 3 s), revisa/ouve cada clipe e pode regravar ou apagar antes de tocar em **Enviar contribuição**. Nada é gravado nem enviado em segundo plano; o upload só ocorre com a tela aberta e o envio pode ser cancelado. O microfone é o mesmo `AudioRecord` 16 kHz mono do assistente; o app não grava o ambiente durante a escuta normal.
- **Dados enviados:** um arquivo ZIP (um lote por contribuição) com até 10 clipes obrigatórios + 1 clipe de ambiente opcional em WAV PCM16 16 kHz mono e um **manifesto técnico pseudonimizado, sem dados pessoais diretos (nome, e-mail, conta, localização, IP)** contendo: `batch_id`, `session_id` e `install_id` (UUIDs v4 aleatórios; o `install_id` é persistente no aparelho e usado para limite de abuso/rate limit e para dividir os conjuntos de treino/validação/teste), versão do app, nome e hash do modelo da wake word, modelo do aparelho e versão da API Android, versão e data/hora UTC do consentimento aceito e, por clipe, `id`, `kind`, `phrase_id`, `condition`, arquivo, duração, pico/RMS em dBFS, razão de clipping, duração de fala pelo VAD e SHA-256 dos bytes PCM16. **Não** vão nome, e-mail, conta, localização, contatos, identificador de publicidade, IMEI, número de série, `ANDROID_ID`, IP, URL do servidor LLM, API key, texto livre ou dados de terceiros.
- **Finalidade:** treinar e avaliar o modelo local de detecção de “oi, Lume” e reduzir falsos disparos (melhorar a wake word). Os dados também podem ser usados para formar conjuntos de treino/validação/teste divididos por contribuidor, aparelho e sessão, com conjunto held-out.
- **Base legal:** seu **consentimento** (LGPD, art. 7º, I), manifestado ao marcar o aceite do texto versionado, e revogável a qualquer momento. O processamento transitório do IP para segurança e limite de abuso se apoia no legítimo interesse do desenvolvedor na segurança do endpoint (art. 7º, IX).
- **Licença e publicação:** os lotes aceitos recebem a licença **CC0 1.0 (domínio público)**; o código do app continua Apache-2.0. Nesta versão o **áudio bruto é privado e não é publicado**. **Caso haja publicação futura** de dataset ou modelo, ela só ocorrerá depois de resolvidas as pendências de licença das fontes já usadas no treino (por exemplo `libritts_r`/`lessac` e RIR) e conforme consentimento aplicável; esta política e a Play Store serão atualizadas antes.
- **Armazenamento e retenção no servidor de contribuição:** lotes ficam em área privada, passam por validação automática e quarentena/moderação e, se aceitos, entram em snapshots versionados do dataset. Lotes rejeitados são apagados em até **7 dias**; itens em quarentena sem moderação concluída são apagados em até **30 dias**; arquivos incompletos de recepção em até **24 horas**; e **todo áudio** (inclusive quarentena, lotes aceitos e snapshots) é removido em até **90 dias após o fim do piloto** (prazo configurável no servidor). O snapshot é congelado no momento (sua imutabilidade vale para metadados/índices, não guarda áudio além de 90 dias). Após o cleanup pós-piloto: `manifests/<batch_id>.json` é o **manifesto sanitizado** (sem `install_id`/`session_id`/`device`/`accepted_at`; mantém `batch_id`, `app`/`wake_model`, `capture`, `clips`/`ambient`, métricas/hashes e `consent.version`/`license`); `snapshots/*/index.json` contém só `contributor_id` pseudônimo (HMAC), `session_key` (HMAC do `session_id`), `batch_id`, `split`, `received_at`, `app`/`wake_model`/`capture`, `clips`/`ambient` (métricas/hashes) e `consent.version`/`license` — **sem** `install_id`/`session_id` cru, `device` ou `accepted_at`. Manifestos sanitizados, índices de snapshot, tombstones e hashes de dedupe ficam por até **2 anos após o fim do piloto** (tombstones por 2 anos da exclusão) e depois são removidos pelo cleanup; backups privados seguem a mesma retenção (áudio não fica além de 90 dias pós-piloto; metadados até 2 anos), com expurgo/rotação após o cleanup. O ingresso pelo proxy reverso (Nginx Proxy Manager) fica **sem registro de acesso** ou com retenção curta, e o IP não é persistido nos metadados do lote. Caso seja escolhido túnel Cloudflare, a Cloudflare pode processar metadados de conexão e atuar como proxy reverso/TLS; a política e o Data Safety serão atualizados e será avaliado TLS ponta a ponta ou Tailscale (enquanto o áudio bruto for privado e o ingresso não usar túnel, a Cloudflare não recebe o conteúdo).
- **Exclusão e direitos:** enquanto o lote **não entrou em um snapshot**, você pode apagá-lo no próprio app (**Contribuições enviadas → Apagar contribuição**, usando o `batch_id` completo e o token guardado no aparelho) ou pedir por e-mail com o `batch_id`. Ao apagar, o lote sai do servidor e `install_id`, `session_id`, modelo do aparelho e API são anonimizados no tombstone, mantendo `batch_id`, hash do token, hashes e datas. **Depois do snapshot** não é possível excluir o lote dos metadados/índices do dataset nem “desaprender” uma voz específica de um dataset já snapshotado/publicado ou de um modelo já treinado; snapshots são imutáveis nos metadados/índices e o áudio é removido em até 90 dias após o fim do piloto (seção 9). Você pode revogar o consentimento e desligar o opt-in em Configurações a qualquer momento; isso vale para o futuro e não desfaz tratamentos já concluídos. Para outros direitos (seção 11), use o contato de privacidade com o `batch_id`.
- **Privacidade e segurança:** o envio não exige conta nem login e usa HTTPS; o áudio da contribuição não vai ao Sentry nem a logs; o app não grava nem envia em segundo plano; só grave a sua própria voz (18 anos ou mais) e não inclua terceiros ou dados pessoais.

## 8. Finalidades e bases legais (LGPD, art. 7º)

| Finalidade | Dados | Base legal |
| --- | --- | --- |
| Executar o pedido que você fez ao assistente (ouvir, transcrever, gerar e falar a resposta) | Áudio, texto, configurações | Execução do serviço que você solicitou, no uso do app (art. 7º, V) e, nas funções opcionais que enviam áudio ou texto ao seu servidor, o seu **consentimento**, dado ao ativá-las (art. 7º, I). Você pode revogá-lo a qualquer momento desligando a opção. |
| Melhorar a wake word “oi, Lume” (piloto opt-in de contribuição de voz) | Clipes de áudio e manifesto técnico pseudonimizado (UUIDs aleatórios, versão/modelo, aparelho/API, métricas/hashes) | **Consentimento** (art. 7º, I), opt-in desligado por padrão e revogável a qualquer momento (seção 7). |
| Segurança e prevenção de abuso do endpoint de contribuição | Endereço IP e metadados de conexão, processados transitoriamente fora do lote | **Legítimo interesse** do desenvolvedor (art. 7º, IX), com coleta mínima e sem associação ao conteúdo. |
| Manter as suas preferências e o modo Sempre ouvindo | Configurações | Execução do serviço (art. 7º, V). |
| Detectar e corrigir falhas, garantir a estabilidade e a segurança do app | Relatórios técnicos de erro | **Legítimo interesse** do desenvolvedor (art. 7º, IX), com coleta mínima, sem dados do conteúdo e sem uso para outra finalidade. |
| Cumprir obrigações legais, se houver | Conforme exigido | Obrigação legal (art. 7º, II). |

Os dados não são usados para perfilamento, publicidade nem decisões automatizadas sobre você.

## 9. Retenção

- **No aparelho:** as configurações, os recibos da contribuição (`batch_id`, token de exclusão, data), o `install_id` e os modelos ficam até você limpar os dados do app ou desinstalá-lo (a chave de cifra do Keystore também deixa de existir). O histórico da conversa não é gravado e some ao fechar o app ou ao tocar em **Limpar**. O rascunho da sessão de contribuição fica em memória e é descartado ao enviar, descartar a sessão ou sair do app; nada é gravado em segundo plano.
- **No seu servidor LLM e no provedor do modelo:** pelo prazo definido por quem os opera. Consulte as políticas deles. O desenvolvedor não tem acesso nem controle sobre isso.
- **No servidor de contribuição do Lume:** recepção incompleta por até 24 horas; lotes rejeitados apagados em até 7 dias; quarentena sem moderação concluída apagada em até 30 dias; **todo áudio** (inclusive quarentena, aceitos e snapshots) removido em até 90 dias após o fim do piloto (configurável), sem guardar áudio além disso (a imutabilidade do snapshot é dos metadados/índices); manifestos sanitizados, índices de snapshot pseudonimizados (HMAC), tombstones e hashes de dedupe mantidos por até 2 anos após o fim do piloto (tombstones por 2 anos da exclusão) e então removidos; backups privados com a mesma retenção (áudio até 90 dias pós-piloto; metadados até 2 anos), com expurgo/rotação após o cleanup. A exclusão pelo app ou por pedido vale enquanto o lote não tiver entrado em um snapshot; depois do snapshot o lote não pode ser excluído dos metadados/índices (e o áudio é removido no prazo de 90 dias pós-piloto).
- **No Sentry:** os relatórios de erro são mantidos por 30 dias no Sentry e depois excluídos.

## 10. Segurança

- A API key é cifrada (AES-256/GCM) com chave protegida pelo Android Keystore.
- Em release, toda comunicação com servidores usa HTTPS.
- Backup do Android desativado.
- O reconhecimento da palavra de ativação e da fala acontece no aparelho por padrão.
- Os relatórios de erro passam por limpeza de dados sensíveis antes do envio.
- A contribuição de voz usa HTTPS sem conta, com limites de tamanho/pedidos e validação no servidor; o áudio não é enviado ao Sentry nem gravado em logs; o token de exclusão fica guardado apenas como hash no servidor; o IP é usado só para segurança/limite de abuso e não entra no lote/manifesto persistido.

Nenhum sistema é totalmente seguro. Se houver um incidente de segurança que possa causar risco ou dano relevante a você, o responsável comunicará você e a Autoridade Nacional de Proteção de Dados (ANPD) nos termos da LGPD.

## 11. Seus direitos (LGPD, art. 18)

Você pode solicitar, a qualquer momento: confirmação de que existe tratamento; acesso aos dados; correção de dados incompletos, inexatos ou desatualizados; anonimização, bloqueio ou eliminação de dados desnecessários, excessivos ou tratados em desacordo com a lei; portabilidade; eliminação dos dados tratados com consentimento; informação sobre com quem os dados são compartilhados; informação sobre a possibilidade de não consentir e suas consequências; e revogação do consentimento.

Como o app não tem conta, a maior parte do controle está nas suas mãos: desligue a transcrição pelo servidor ou a voz do LiteLLM nas Configurações; toque em **Limpar**; desligue o opt-in da contribuição de voz; apague uma contribuição enviada enquanto ela não estiver em snapshot; apague os dados do app ou desinstale-o. Para o que está no **Sentry** (por exemplo, pedir exclusão dos relatórios ligados ao identificador da sua instalação), escreva para **[home.assistant@tieuil.com.br](mailto:home.assistant@tieuil.com.br)** informando a versão do app e, se possível, o identificador da instalação. Para a **contribuição de voz**, informe o `batch_id` completo (visível em Contribuições enviadas) para exclusão antes do snapshot ou para exercer seus direitos; depois do snapshot, a exclusão do lote ou a remoção de uma voz de um modelo já treinado não é possível (seção 7). Para o que está no **seu servidor LLM** ou no provedor do modelo, fale com quem o opera.

Responderemos no prazo previsto em lei. Você também pode reclamar à ANPD (<https://www.gov.br/anpd>).

## 12. Crianças e adolescentes

O Lume não é direcionado a crianças e não coleta intencionalmente dados de menores de 18 anos. A contribuição de voz do piloto é restrita a maiores de 18 anos; não grave outras pessoas nem dados pessoais. O tratamento de dados de crianças e adolescentes depende do melhor interesse deles e, para crianças (menores de 12 anos), do consentimento específico de um dos pais ou responsável legal (LGPD, art. 14). Se você acredita que um menor usou o app sem essa autorização, entre em contato para que o relatório ou lote correspondente seja excluído antes do snapshot.

## 13. Escopo e distribuição

Esta política vale para o app Lume - Android Assistant (`com.tiago.lume`) distribuído pela Google Play e para o uso no Brasil, sob a LGPD. Hoje o app é distribuído em canal de teste/privado da Google Play; a política já vale para quem o instalar.

## 14. Alterações desta política

Esta política pode ser atualizada, por exemplo, quando o app ganhar novas funções que tratem dados. A versão e a data de vigência ficam no topo. Mudanças relevantes serão destacadas aqui e, quando exigido, comunicadas no app ou na página da Play Store antes de entrarem em vigor. O histórico de versões fica no repositório do projeto (`docs/legal/privacy-policy.md`). Se o piloto de contribuição mudar de áudio bruto privado para dataset público ou usar outro ingresso (ex.: túnel Cloudflare), esta política e a declaração de Data Safety serão atualizadas antes.

## 15. Contato

**[home.assistant@tieuil.com.br](mailto:home.assistant@tieuil.com.br)**

Código-fonte e páginas do projeto: <https://github.com/tiheat/lume-android-assistant>.
