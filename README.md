# EMA

## Windows laptop edition

A separate Windows 10/11 x64 desktop preview is available under
[`desktop/windows`](desktop/windows/README.md), with local voice transcription, typed
commands, the offline knowledge brain (calculations, dates, world clock, country facts,
dictionary), timers, start-with-Windows, Windows settings access and guarded UI
Automation. Download the portable `EMA-Windows-x64` artifact from the **EMA Windows
Build** workflow after a successful run.
It is not full Android feature parity; read the capability matrix and validation limits
before use. The Android app below remains a separate build.

A native Android digital assistant. EMA performs phone and app actions **itself,
deterministically, on the device**. AI is an optional second layer that is only
consulted when the on-device layers genuinely cannot resolve a request.

EMA is fully usable with no AI backend at all — no API key, no network call, no
degraded mode.

---

## Design principle: native first, AI second

Every request passes through the same ordered layers. Each one is deterministic
and offline; the AI is last and optional.

| Layer | Component | Responsibility |
| --- | --- | --- |
| 0 | `EmaAssistantMode` | Which layers are allowed to answer (persisted, user-visible) |
| 1 | `EmaNativeCommandPlanner` | Normalizes input and splits compound requests into steps |
| 2 | `EmaCommandGrammar` | Parses speech into a typed `EmaCommand` (play, send, call, alarm, …) |
| — | `EmaCommandRouter` | Literal device commands: volume, brightness, torch, screen, clock, files |
| 3 | `EmaNativeFallbackInterpreter` | Recovers intent from loose wording using installed apps as ground truth |
| 4 | `CentralHubClient` + `EmaAiCommandInterpreter` | **Optional.** Knowledge answers, and canonical-command proposals for unusual wording |
| exec | `EmaAppActionEngine` | Intents → deep links → visible UI → screen control → OCR |
| screen | `EmaAccessibilityService` | Bounded search-and-select, send-button resolution, media transport, audio state |
| verify | `EmaExecutionVerifier` | Decides what EMA may honestly claim succeeded |

Supporting pure components (no Android types, fully unit tested):
`EmaAppResolver`, `EmaSendControlResolver`, `EmaTimeParser`, `EmaNodeSnapshot`,
`EmaJson`, `EmaSystemCommandVocabulary`, `ContactLookup`.

### Assistant modes

Selectable in the app under **Assistant brain**, or by voice:

- **Native first (AI as fallback)** — default. EMA performs every action itself
  and consults the AI only for requests needing outside knowledge.
- **Native only (no AI calls)** — EMA never contacts any AI service. Requests
  needing outside knowledge get an honest explanation instead of a network call.
- **AI-assisted wording (native execution)** — the AI may propose canonical
  commands for unusual phrasing. EMA still executes and verifies everything
  itself. The AI never performs an action and never authorises one.

Say *"what mode are you in"*, *"turn off AI"* or *"turn on AI"* to inspect or
change this by voice.

EMA also includes an offline English WordNet dictionary. Ask **“define bank”**,
**“what does resilience mean?”**, **“spell café”**, **“how many letters in EMA?”**
or **“alphabet.”** Multiple meanings are listed without guessing the intended
sense. A curated modern-English layer adds digital-age words that WordNet 3.0
misses, so **“what does podcast mean?”** or **“define phishing”** are answered
offline too. The dictionary does not know every word or understand every
sentence; see the [coverage and source notes](docs/QUESTION_COVERAGE.md).

EMA also answers basic country facts offline from bundled open data covering
253 countries and territories. Ask **“what is the capital of Ghana?”**,
**“what is the population of Nigeria?”**, **“where is Ghana?”**,
**“what currency does Japan use?”** or **“how many countries are in Africa?”**
Unknown places fall through to the other layers, and a missing field is
reported honestly rather than guessed. The offline world clock answers
**“time in Lagos”**, **“time in Kano”** or **“time in Nigeria”** from bundled
city and country tables with daylight-saving rules.

For weather, say **“weather in Lagos, Nigeria”** or **“weather in Lagos,
Nigeria tomorrow.”** EMA can fetch Open-Meteo current data or a daily forecast
directly, without SearXNG or AI, when online and not in native-only mode. For other live searches or news feeds, configure an HTTPS
SearXNG instance and/or RSS/Atom feed in **Optional live information**. Say
**“search on weather in Lagos”** or **“read my news feed.”** Choose EMA (the default), Google, or both
for web search. EMA search uses your configured SearXNG instance and summarizes
snippets on-device by default; an AI summary can be chosen in settings. EMA's live requests use internet, are disabled in
native-only mode, and do not affect the offline dictionary. See
[setup and privacy details](docs/LIVE_INFORMATION.md).

For an explicitly requested online reference, say **“Wikipedia lookup Lagos”**
or **“look up Ada Lovelace on Wikipedia.”** EMA retrieves an exact English
Wikipedia article excerpt with a source link and retrieval time. This sends the
article title to Wikipedia, even in native-only mode; no lookup happens
implicitly. It is not a live news or weather service, and the source can be
inaccurate or out of date. See [question coverage](docs/QUESTION_COVERAGE.md).

---

## How actions actually complete

Two flows are worth calling out, because "the app opened" is not the same as
"the task finished".

**Playing a specific song.** EMA opens the app, reveals its Search entry, types
the query, selects the first matching result, and starts playback. Completion is
decided from the requested app's active Android media session: its state must
be playing and its title/artist must match the request. This needs EMA notification
access. Audio from some other song or app is not proof of success. Without usable
metadata, EMA reports that it cannot verify playback.

**Sending a message.** EMA opens the conversation (deep link where the app
supports one: `wa.me`, `mailto:`, `smsto:`), types the body, then verifies the exact recipient in the chat header and the exact body in
the composer before pressing Send. Controls are scoped to the target app, not
mixed with keyboard or assistant controls. A new matching chat bubble and an
empty composer are required for confirmation; short bodies additionally require
composer focus. This confirms visible submission, not delivery.

**Reporting policy.** EMA claims success only on observable evidence. When a step
succeeds and a later one does not, the result is worded as partial progress —
"I opened WhatsApp, but could not find its Send control" — never as success.

---

## Setup

EMA needs a few Android grants before it can act as a system assistant. The app
lists them as buttons on its main screen.

1. **Microphone and Contacts** — requested at first launch.
2. **Assistant role** — *Set EMA as digital assistant*. Uses `RoleManager` on
   Android 10+; on older releases EMA opens the system assistant settings.
3. **Screen control** — *Enable EMA screen control* turns on the accessibility
   service. Required for UI automation, send-button resolution and screen
   reading. Without it EMA still performs every intent-based action and says
   plainly what it could not do.
4. **Notification access** — for reading and dismissing notifications.
5. **All-files access** — for the file commands.
6. **Exact alarms** — for reminders; Android 12+ requires the user to grant this.
7. **Modify system settings** — requested on demand by the brightness commands.
8. **Camera** — only for the torch on devices whose camera stack enforces it.

### Central Hub (optional AI layer)

The AI layer talks to the Central Hub shared AI tunnel. EMA holds **no LLM API
key**.

The endpoint is resolved in this order:

1. A URL saved in the app (*Central Hub address* field), stored in the
   `ema_tunnel` preferences.
2. The build-time default: `-PemaHubUrl=https://…`, or the `EMA_HUB_URL`
   environment variable, or the value in `app/build.gradle.kts`.

```bash
gradle :app:assembleRelease -PemaHubUrl="https://<your-hub>/functions/v1/ai-tunnel"
```

If no endpoint is configured, or the assistant mode disallows AI, EMA answers
from the device only and says so. The AI is never allowed to make a native action
fail.

---

## Building

| | |
| --- | --- |
| minSdk / target / compile | 26 / 35 / 35 |
| Kotlin / AGP / JVM | 2.0.21 / 8.7.3 / Java 17 |
| Dependencies | core-ktx, activity-ktx, ML Kit text recognition, ML Kit image labeling |

```bash
gradle :app:assembleDebug        # debug APK
gradle :app:assembleRelease      # minified, resource-shrunk release APK
gradle :app:testDebugUnitTest    # unit tests
```

The repository has no Gradle wrapper; CI provisions Gradle 8.9.

### Getting a build

Download EMA directly from the GitHub rolling release
[`apk-latest`](../../releases/tag/apk-latest); no app store is needed. The APK is
large because the offline wake model is bundled, so a connection with enough
data and storage is needed. CI publishes:

- **`ema-release-signed.apk`** — installable release, available only when a
  persistent release signing key is configured and signing succeeds.
- **`ema-debug.apk`** — debug-signed for testing; CI may use a different debug
  key on a later run, so updates over an existing installation may fail.
The raw Gradle release output is unsigned and is not distributed on the rolling
release. It cannot be installed without signing.

They are published as release assets rather than run artifacts because GitHub
Actions artifact storage is quota-limited, and a quota failure silently drops the
upload. Release assets use separate storage.

### Release signing

To publish an update-compatible release APK, configure a persistent release
signing key in GitHub Actions secrets:

- `EMA_SIGNING_KEYSTORE_BASE64`: base64 of the private release keystore.
- `EMA_SIGNING_STORE_PASSWORD`: keystore password.
- `EMA_SIGNING_KEY_ALIAS`: release key alias.
- `EMA_SIGNING_KEY_PASSWORD`: key password.

Configure these privately in GitHub; never commit the key or paste secrets into
chat. Use and securely back up the **same** release key for future updates.
A different signing certificate cannot normally update the existing app; do not
uninstall an existing app without backing up its data first. CI aligns and signs
the release APK and verifies its signature before distributing it on GitHub.
If secrets are missing there is no signed release; partial settings or a failed
signature stop the build. Pull-request builds never publish release assets.

The build no longer publishes to AEM Store. Already downloaded unsigned APKs are
not repaired by this change. `INSTALL_PARSE_FAILED_NO_CERTIFICATES` can indicate
an unsigned, corrupted or incorrectly packaged APK; verify the exact downloaded
file using `apksigner verify --verbose --print-certs`. A successful signature
check alone does not guarantee compatibility with an installed version or device.

---

## Tests

Unit tests are pure JVM — no Robolectric, no emulator. They cover the layers
where correctness is decidable without a device: command parsing, app resolution,
send-control scoring, time understanding, contact ranking, playback evidence, the
JSON reader, and the AI contract.

```bash
gradle :app:testDebugUnitTest
```

CI runs them before building any APK, and publishes the HTML report as an
artifact.

Two tests are structural rather than behavioural, and are the ones to look at
first if a change breaks:

- **`everyAdvertisedCommandPassesTheDeviceActionGate`** — every canonical command
  EMA offers the AI must be one EMA can execute. The prompt's vocabulary is
  *generated* from `CANONICAL_COMMANDS`, so what EMA advertises and what EMA can
  do cannot drift apart.
- **`theGrammarCanReparseItsOwnCanonicalOutput`** — AI proposals are re-executed
  through the same grammar, so a command whose canonical form cannot be read back
  would be silently dropped.

Natural-language understanding, multi-step planning and result selection have
their own suites:

- **`EmaUnderstandingCorpusTest`** reads `app/src/test/resources/ema_understanding_corpus.tsv`.
  Each line is a request and the meaning frame it must produce. It covers the
  five equivalent "message Daniel" formulations, word order, corrections,
  pronouns, content words inside message bodies, private apps and follow-ups.
  To improve understanding, add a failing line, then fix the logic (see
  [docs/UNDERSTANDING_AND_EXECUTION.md](docs/UNDERSTANDING_AND_EXECUTION.md)).
- **`EmaPlanExecutorTest`** covers ordering, dependent-step skipping, bounded
  retries, timeouts with late callbacks ignored, cancellation, and
  duplicate-send protection.
- **`EmaResultExtractorTest` / `EmaResultSelectionFlowTest`** use recorded
  result screens (`EmaResultScreens`) and a fake device. They cover ads,
  first/third/last, scrolling for more, going back from a player to the list,
  refusing "longest" when no lengths are shown, and playback verified by the
  media-session title.
- Knowledge, memory, the capability registry, the wake detector and audio gate
  ([docs/WAKE_WORD.md](docs/WAKE_WORD.md)), and TTS voice selection.

Device-dependent behaviour — whether a specific app's accessibility tree exposes
its Send button — cannot be unit tested and is deliberately isolated in
`EmaSendControlResolver`, which is pure and scored against recorded node
snapshots.

---

## Known limitations

- UI automation depends on what each app exposes to accessibility. Where an app
  exposes nothing usable, EMA reports that honestly instead of guessing.
- The torch requires camera permission on some OEM builds; without it EMA says so.
- Screenshots use the accessibility global action and need Android 9+.
- Reminders are one-shot. Recurring work is handled by routines.
- Understanding is rule-based English. It covers families of phrasings, not all
  of English. Unknown phrasings get an honest "I didn't understand" and can be
  collected locally (opt-in) for the corpus.
- "Longest / newest / most viewed" work only when the app shows that metadata on
  screen. Playback can be verified only with notification access.
- Screen-off "Hey EMA" costs battery (continuous microphone and a partial wake
  lock). See [docs/WAKE_WORD.md](docs/WAKE_WORD.md).
- Voice quality is limited to the TTS voices installed on the phone. EMA picks
  the best installed one and links to Android's voice downloads. No neural voice
  is bundled.

---

## Repository scope

Native Android only. **Projects Continuity** and **Central Hub** are separate
repositories and are not part of this one.

Public foundations reviewed: Orbit Assistant, DeVA, OpenDroid. Their provider
layers were not copied into this project.

## Native action polish and device validation

The home screen now prioritizes the command box, voice capture, status and
editable example requests. Permissions, voice preferences and the optional AI
configuration live under **Setup & preferences**. Examples populate the input;
they do not send messages just because they were tapped.

App-directed shorthand is handled without an AI call, including:

- `open WhatsApp text Daniel I am coming home`
- `open Spotify play Arcade`
- `open YouTube then play Arcade`
- `open Signal then message Daniel Smith saying I am coming home`

Use `saying` for multi-word contact names so EMA does not guess where the name
ends and the message begins. The same planning applies to installed apps, not
only the examples above. Execution still depends on each app's intents and
accessible controls; this is not a promise that arbitrary tasks work in every app.

**Session wake phrase:** opt in under Setup & preferences. While Android's EMA
assistant session is visible, speech requires `Hey EMA <request>`, or `Hey EMA`
followed by one request within ten seconds. Each request consumes the wake.
Typed input bypasses this voice-only gate. This session gate is separate from the opt-in screen-off service described below. Recognition uses Android's
selected speech provider, which may require a network connection even though
command planning itself is offline.

**Message safety:** only the exact requested body read back from the composer
may be submitted. Existing transcript text is not treated as a composed message.
Verification requires an empty composer plus transcript evidence, and verification
retries only observe — they never press Send again. A foreground-package change
stops composition/verification instead of typing into a different app. Visible
chat evidence confirms submission, not delivery to the recipient.

Before claiming release readiness, test on a physical Android phone with screen
control enabled:

1. Send to a uniquely named test contact in WhatsApp; verify recipient, exact body
   and only one sent message, including when that body already exists in chat.
2. Change apps while composition is loading; confirm EMA stops without typing.
3. Play a specific track in Spotify and YouTube; verify the actual title and audio,
   not merely app launch. Account restrictions, ads and login screens may block it.
4. Search an additional installed app and test a missing/ambiguous contact.
5. Enable the session wake gate: ambient speech does nothing, inline wake works,
   standalone wake accepts one request, and a second request needs a new wake.
6. Test reminders with exact-alarm permission both allowed and denied. Scheduling
   implementation is unchanged by this update.

The repository's JVM regression tests cover shorthand planning, message evidence
and wake-gate transitions; app UI behavior still requires the device checks above.


## Diagnostics and learning (on the phone)

- **Copy last runs** (Setup & preferences, next to the learning log) copies the
  last 20 requests: what EMA heard, which layer answered, every plan step with
  its outcome and message, the timings, the foreground package samples and
  whether screen control was on. The recognised text is cut to 40 characters
  and anything that looks like a secret is withheld. "EMA, why did that fail?"
  reads the last failing step out loud.
- EMA remembers what the owner teaches it: the "remember" shortcuts, and a
  small learning layer on top (corrections such as "no, I meant X", a
  rephrase after a failure, a misheard word, and which app the owner really
  uses). A link is used only after a confirmation or a second sighting, never
  inside the text of a message, a search or a reminder, and "Forget what you
  learned" clears it without touching the remembered shortcuts. Everything
  stays on the phone.

## Built-in offline speech-to-text & speech recognizer

EMA ships with its own full offline English speech-to-text engine
(`EmaOfflineSpeechEngine`), system-registered Android 8–15
`EmaRecognitionService`, system-wide voice input dialog
(`EmaRecognizeSpeechActivity`), and universal offline audio decoder
(`EmaOfflineAudioDecoder`), sharing a single verified, reference-counted
on-device model instance (`EmaOfflineSpeechModel`) with **Hey EMA** so voice
commands, follow-up confirmations, voice dictation and local audio/voice-note
transcription (`.wav`, `.m4a`, `.mp3`, `.opus`, `.ogg`, `.flac`, `.aac`, `.amr`,
`.3gp`, `.webm`) run with zero internet, zero external speech apps, zero API
keys and no duplicate RAM.

- **Signal, hardware & decoding pipeline:** exclusive transient assistant audio
  focus + BLE/USB/wired/Bluetooth headset routing (`EmaAudioCaptureRouter`),
  75 Hz high-pass filter, exact-reconstruction 3-band adaptive Wiener noise
  suppression, adaptive speech-band VAD with 360 ms pre-roll, speech-gated AGC
  and soft-knee limiting, sinc anti-aliased resampling (4–192 kHz, 1–8 ch),
  cadence/hesitation smart endpointing, audio-quality diagnostic hints,
  multi-segment N-best lattice assembly with pause-aware paragraphing,
  MBR/ROVER consensus + verified owner correction rescoring, rich inverse text
  normalization (spoken times, phone numbers, compound ordinals, signed numbers,
  percentages, emails, domains, `"scratch that"` editing and dictation
  punctuation) and margin-gated phonetic grounding for apps, contacts and
  on-screen controls — while leaving message/search/typed bodies intact.
- **Owner-controlled modes & offline transcription** (in Setup & preferences or
  by voice): *EMA offline first* (default), *EMA offline only* (strict private —
  never calls external speech services), and *System recognizer first*
  (automatic offline failover across 19 regional English locales). Tap
  **Dictate** for continuous voice typing, tap **Audio** (or share any voice
  note to EMA) to transcribe recordings offline with zero extra storage
  permissions, or say *"offline speech status"* / *"transcribe last recording"*.
- Full technical design and limits: `docs/OFFLINE_SPEECH.md`.

## Screen-off Hey EMA service

**Implemented but not yet device-certified.** A dedicated microphone foreground
service (`EmaWakeWordService`) shares `EmaOfflineSpeechModel` with a restricted
wake vocabulary. It is not Android `SpeechRecognizer` in a retry loop and sends
no idle audio to a server. Once triggered, it releases `AudioRecord` and signals
`EmaOfflineSpeechEngine` (or the configured fallback recognizer in
*System recognizer first* mode) so command recognition runs offline with zero
model reload.

### The personal voice check (optional, on the phone)

EMA can learn the owner's own "Hey EMA" so that a television saying "Hey EMA"
no longer wakes the phone. In Setup & preferences, **Teach EMA my voice** (or
the voice command "EMA, learn my voice") asks for eight repetitions. The
samples stay in the app's private storage; nothing is uploaded and no account
is needed.

- Without a profile, the wake word behaves exactly as before: the decoder
  alone decides.
- With a profile, the decoder only makes a **candidate** and a second stage
  compares the sound with the owner's own recording (MFCC features, dynamic
  time warping). A candidate that does not fit is thrown away.
- The threshold is measured from the owner's own samples, not guessed. A
  candidate that was thrown away, and a wake the owner rejects with "not you",
  are learned as negative examples and raise the threshold.
- `docs/WAKE_WORD.md` has the on-phone checklist: hits per 10 tries and false
  wakes per hour of television, before and after the enrollment. **Those
  numbers are not known yet** - they have to be measured on the phone.

### Setup — no extra app or model import

1. Install EMA and enable **screen-off Hey EMA** in Setup & preferences. Grant
   microphone and notification permissions. No account, API key, file picker,
   companion application or runtime model download is required.
2. The first start automatically prepares the built-in model from APK assets
   into EMA's private, non-backed-up storage. The notification reports preparation
   rather than claiming to listen before the engine is ready.
3. Select EMA as Android's digital assistant for direct activation. Without that
   role, use the listening notification to open EMA.
4. Say **Hey EMA**, pause for activation, then give your request. The bundled
   English model uses the pronunciation **Hey Emma**; accents/pronunciations need
   physical-device validation.

### How the self-contained APK is built

The variant-specific `prepareDebugBundledWakeModel` /
`prepareReleaseBundledWakeModel` tasks retrieve the unmodified small English model during
**development/CI builds**, not on the user's phone. It pins SHA-256
`30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498`, checks required
model files and packages the archive as `assets/ema-wake-model.zip`. A corrupt or
unavailable model fails the APK build; there is no model-less release fallback.
The primary source is the official Vosk distribution; the GitHub mirror is
accepted only if its bytes match the same pinned digest. Build-generated binary
assets remain outside Git. Normal cached Gradle builds reuse the generated asset.

The approximately 41 MB archive increases APK size; preparation needs additional
private storage (extracted model plus a temporary archive). No "download model"
step is exposed to end users. Updates preserve the prepared matching model. An
interrupted first preparation can be retried safely. Runtime integrity checking,
bounded extraction and private staging prevent partially prepared assets being
used as a ready model.

The model is third-party Apache-2.0 data, not an EMA-trained model. Its copyright,
license and attribution are included in APK assets. CI verifies **both** debug and
release APKs contain the exact archive, required files and license notices using
`tools/verify_bundled_wake_model.py` before publication.

### Power, lifecycle and security

- EMA uses the phone's physical microphone and Android audio HAL for capture,
  a cheap PCM energy gate with 300 ms pre-roll/1.2 s trailing silence, then local
  restricted-vocabulary decoding. Quiet-room frames bypass the heavier decoder.
  These optimizations are **not a hardware DSP hotword engine** and do not
  establish a measured low-power battery budget. Continuous AudioRecord and a partial wake lock keep it eligible to run
  with the screen off; the bounded wake lock is renewed only during capture and
  released on pause/stop/error. Battery consumption must be measured before a
  production release, especially on Android Go.
- The notification reports listening, handoff or blocked activation and includes
  **Stop listening**. The app detects when no live service exists and labels
  listening stopped instead of trusting an old persisted “listening” message.
- Android may stop or silence microphone capture (privacy toggle, permission
  revocation, task-manager Stop, force-stop, OEM policy). Capture errors stop the
  service; there is no restart loop or evasion of Android restrictions. Reopening
  EMA and pressing Resume is the recovery path.
- A reboot restores schedules as before, but **does not automatically start a
  microphone service**. It records stopped status and posts a resume notification
  when notification permission permits. Modern Android restricts microphone FGS
  starts from boot/background. Force-stopped apps cannot promise reboot recovery.
- The selected VoiceInteractionService requests assistant activation and screen
  wake where Android permits. A notification PendingIntent is the fallback when
  Android blocks background UI. A secure keyguard is never bypassed: the assistant
  blocks command execution while locked, and **Unlock securely** invokes Android's
  keyguard credential/biometric UI. App message typing/sending also rechecks lock.
- This is not a guarantee of immediate screen-on activation on every OEM/Go build.
  A notification tap may be necessary. No full-screen-intent permission is used.

### Acceptance checklist (physical device required)

- Test Android 8/10/12/14/15+ and an actual Android Go device, on battery with the
  screen off for at least 30 minutes; measure battery drain and capture continuity.
- Deny/revoke microphone and notifications; toggle microphone privacy; stop the
  service through its notification, Android task manager and force-stop. Confirm
  truthful stopped status, no automatic permission prompts in the background, and
  successful user-initiated resume.
- Reboot with listening opted in: verify resume notification rather than an
  illegal microphone-service start. Repeat with notifications disabled.
- Test wake false triggers against music/conversation and multiple Lagos accents.
  Verify that the detector releases the mic, one command is captured, and closing
  the session resumes idle capture without double listeners.
- Test secure PIN/biometric lock: no message is typed/sent while locked; credentials
  are required before commands. Repeat with EMA not selected as system assistant.
- WhatsApp: check exact resolved contact, draft and one new bubble; include an old
  identical message, wrong-chat header, local-format phone number and app switch
  during composition. Unsupported/ambiguous accessibility evidence must stop, not
  guess. Local numbers without an international prefix use visible chat search.
- Spotify/YouTube: start another song first, request Arcade, and verify session
  package/title/state. Wrong track, paused state, missing notification permission,
  login/ads/paid playback restrictions must never be reported as confirmed play.

Added pure regression tests cover recipient/body evidence, transcript counting,
and requested-app/title playback evidence. Static Kotlin syntax/resource checks
are not a substitute for an Android build or these device acceptance checks.

Wake-triggered assistant sessions are one-shot: after the response finishes
speaking (or a short display period when TTS is unavailable), the session closes
and idle detection can resume. Manually opened conversation sessions retain their
existing microphone-mode behavior. If a command needs clarification, the current
one-shot response asks for it; invoke EMA again with the clarified full request.


### Hardware wake-word boundary

The stock Android APK does not claim a DSP integration. On Android 15's platform
source, `AlwaysOnHotwordDetector` and its `VoiceInteractionService` creation APIs
are hidden/system APIs, not normal third-party SDK APIs. Selecting the assistant
role does not manufacture access to a DSP or enroll a new manufacturer's sound
model. EMA does not use reflection, hidden-API exemptions, accessibility tricks,
or fake "hardware enabled" flags to conceal this boundary.

A genuine hardware path requires an OEM/system-image integration: a compatible
SoundTrigger HAL/DSP, an enrolled **Hey EMA** sound model in the format that
hardware accepts, a platform-approved hotword service, appropriate privileges,
and a verified hardware-trigger callback into EMA's existing activation flow.
Those pieces must be built/tested for the specific phone or firmware. A Vosk ZIP
is not a DSP sound model. That firmware work cannot be supplied by an ordinary
APK update or inferred from whether a microphone exists. Until such integration
is available, the built-in microphone/local-engine path is the honest portable
implementation; no external app or end-user model installation is required.
