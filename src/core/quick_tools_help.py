"""Bilingual (EN / FR-CA) HTML help content with deep explanations and examples for all 7 Tech Quick-Tools tabs."""

from __future__ import annotations

QUICK_TOOLS_HELP_TABS: tuple[tuple[str, str, str], ...] = (
    ("entities", "🔎 Entities & AI Extract", "🔎 Entités & IA"),
    ("generators", "⚙️ IT Generators", "⚙️ Générateurs TI"),
    ("decoders", "🔐 Decoders & Token Inspector", "🔐 Décodeurs & Jetons"),
    ("network", "🌐 Network, Subnet & DNS", "🌐 Réseau, Sous-réseau & DNS"),
    ("mail_headers", "📧 Email Header Analyzer", "📧 Analyseur d'en-têtes"),
    ("error_codes", "📚 Error & Event Lookup", "📚 Erreurs & Événements"),
    ("commands", "💻 Read-Only Command Library", "💻 Bibliothèque de commandes"),
    ("dictionary", "📚Dictionary", "📚Dictionnaire"),
)

_TAB_CONTENT: dict[str, tuple[tuple[str, str], tuple[str, str]]] = {
    "entities": (
        (
            "Entities & AI Extract — Complete Guide",
            """
            <p>Scans your active ticket scratchpad the instant Tech Quick-Tools opens using <b>zero-latency regex</b> (works 100% offline), then optionally enriches results using <b>Local Ollama</b> without ever blocking the editor.</p>

            <h3>1. Instant Regex Extraction &amp; Smart Routing</h3>
            <p>Every detected indicator is deduplicated, searchable from the top filter box, and ready for <b>double-click copy</b> or one-click <b>Open in Tab →</b> routing:</p>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr>
                <th align="left">Entity Type</th>
                <th align="left">Example Detected in Note</th>
                <th align="left">Open in Tab → Target</th>
              </tr>
              <tr>
                <td><b>👤 Emails / UPNs</b></td>
                <td><code>alice.smith@contoso.com</code></td>
                <td>Tab 7 — Command Library (prefills <code>{UPN}</code> &amp; <code>{DOMAIN}</code>)</td>
              </tr>
              <tr>
                <td><b>🆔 GUIDs / Object IDs</b></td>
                <td><code>40000000-0000-4000-8000-000000000001</code></td>
                <td>Tab 7 — Command Library (prefills <code>{GUID}</code>)</td>
              </tr>
              <tr>
                <td><b>🌐 IPv4 Addresses</b></td>
                <td><code>192.168.10.25</code> (skips invalid <code>999.1.1.1</code>)</td>
                <td>Tab 4 — Network, Subnet &amp; DNS</td>
              </tr>
              <tr>
                <td><b>🔌 MAC Addresses</b></td>
                <td><code>aa:bb:cc:dd:ee:ff</code> / <code>aabb.ccdd.eeff</code></td>
                <td>Tab 4 — MAC Normalizer</td>
              </tr>
              <tr>
                <td><b>🎫 Ticket IDs</b></td>
                <td><code>INC-4092</code>, <code>SR10203</code>, <code>CHG-8812</code></td>
                <td>Tab 3 — Smart Auto-Detect</td>
              </tr>
              <tr>
                <td><b>🔗 URLs &amp; SafeLinks</b></td>
                <td><code>https://nam12.safelinks.protection.outlook.com/...</code></td>
                <td>SafeLink → Tab 3 (Unwrap) · Direct URL → Tab 4 (Host)</td>
              </tr>
              <tr>
                <td><b>🔑 JWT Tokens</b></td>
                <td><code>eyJhbGciOi...eyJ0aWQiOi...</code></td>
                <td>Tab 3 — JWT / Entra Token Inspector</td>
              </tr>
              <tr>
                <td><b>⚠️ Error Codes</b></td>
                <td><code>AADSTS53003</code>, <code>0x80070005</code>, <code>5.7.1</code></td>
                <td>Tab 6 — Error &amp; Event Lookup</td>
              </tr>
              <tr>
                <td><b>📋 Event IDs</b></td>
                <td><code>Event ID 4625</code>, <code>Event #4740</code></td>
                <td>Tab 6 — Error &amp; Event Lookup</td>
              </tr>
            </table>
            <p class="hint">IPv4 addresses like <code>10.5.1.1</code> are guarded so <code>5.1.1</code> is <b>never</b> falsely flagged as an Exchange NDR code.</p>

            <h3>2. Inline Company Match Strip</h3>
            <p>Selecting an email, URL, or tenant GUID automatically checks your local Company Directory (0 ms, no Ollama required):</p>
            <ul>
              <li><b>Matched company:</b> Shows <code>Matched: Alpine Ski Resort [⭐ VIP]</code> with buttons for <b>Assign to Ticket</b>, <b>Open 🏢</b> (Company Directory), and <b>M365 ⚡</b> (pre-selects the company in M365 Launcher).</li>
              <li><b>Personal domains:</b> Generic providers like <code>gmail.com</code> or <code>outlook.com</code> are skipped automatically so you never clutter the directory.</li>
              <li><b>Unknown business domain:</b> Shows <code>Not in Directory: newclient.ca</code> and exposes <b>+ Add Company</b> pre-filled with that domain or tenant GUID.</li>
            </ul>

            <h3>3. Optional Local Ollama Enrichment</h3>
            <p>When the top-right pill shows <b>● Ollama Ready</b>, three async actions become active (all run in the background — if Ollama is offline, instant regex and all offline tabs remain 100% usable):</p>
            <ul>
              <li><b>✨ AI Classify:</b> Tags roles such as <code>[Affected User]</code>, <code>[Suspicious Sender]</code>, or <code>[Device]</code> and discovers extra indicators (hostnames, error codes). <b>Copy Selected</b>, <b>Insert into Note</b>, and <b>☁️ Send UPN/GUID to M365 Target</b> always strip the display <code>[Role]</code> tag so only the raw value is pasted.</li>
              <li><b>📸 Scan Clipboard:</b> Take a screenshot with <code>Win+Shift+S</code>, then click to run local vision OCR (auto-downscaled to ≤ 1600 px) and merge extracted errors, UPNs, and hostnames into the list plus a collapsible <b>Local AI Result</b> card.</li>
              <li><b>🔍 Explain Selected:</b> Decodes the selected error code, Event ID, NDR, or entity using surrounding note context and M365 diagnostic hints.</li>
            </ul>

            <h3>4. Worked Example</h3>
            <pre>Ticket note snippet:
"bob@contoso.com got mail from phish@bad.example (Event ID 4625, AADSTS53003)
 on 10.20.30.40 — see https://nam12.safelinks.protection.outlook.com/?url=https%3A%2F%2Fevil.example"

1. Instant extraction finds email, Event ID, AADSTS53003, IPv4, and SafeLink.
2. Select AADSTS53003 → click "Open in Errors →" → instant meaning &amp; fixes on Tab 6.
3. Select the SafeLink → click "Open in Decoders →" → unwrapped URL on Tab 3.
4. Select bob@contoso.com → click "☁️ Send UPN/GUID to M365 Target" → jumps to M365 Launcher.</pre>

            <div class="tip"><b>Tip:</b> Use the top-bar <b>Insert: EN / FR-CA</b> selector to switch the language of triage headings inserted into your ticket note. It defaults to your saved <i>Default Summary Language</i> preference.</div>
            """,
        ),
        (
            "Entités & IA — Guide complet",
            """
            <p>Analyse votre billet actif dès l'ouverture de Tech Quick-Tools grâce à des <b>regex instantanées</b> (100 % hors ligne), avec enrichissement optionnel par <b>Ollama local</b> sans jamais bloquer l'éditeur.</p>

            <h3>1. Extraction instantanée et routage intelligent</h3>
            <p>Chaque indicateur détecté est dédupliqué, filtrable en haut et prêt pour la <b>copie par double-clic</b> ou le bouton contextuel <b>Open in Tab →</b> :</p>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr>
                <th align="left">Type d'entité</th>
                <th align="left">Exemple détecté</th>
                <th align="left">Cible Open in Tab →</th>
              </tr>
              <tr>
                <td><b>👤 Emails / UPNs</b></td>
                <td><code>alice.smith@contoso.com</code></td>
                <td>Onglet 7 — Commandes (préremplit <code>{UPN}</code> et <code>{DOMAIN}</code>)</td>
              </tr>
              <tr>
                <td><b>🆔 GUIDs / Object IDs</b></td>
                <td><code>40000000-0000-4000-8000-000000000001</code></td>
                <td>Onglet 7 — Commandes (préremplit <code>{GUID}</code>)</td>
              </tr>
              <tr>
                <td><b>🌐 IPv4 Addresses</b></td>
                <td><code>192.168.10.25</code> (ignore <code>999.1.1.1</code>)</td>
                <td>Onglet 4 — Réseau, Sous-réseau &amp; DNS</td>
              </tr>
              <tr>
                <td><b>🔌 MAC Addresses</b></td>
                <td><code>aa:bb:cc:dd:ee:ff</code> / <code>aabb.ccdd.eeff</code></td>
                <td>Onglet 4 — Normaliseur MAC</td>
              </tr>
              <tr>
                <td><b>🎫 Ticket IDs</b></td>
                <td><code>INC-4092</code>, <code>SR10203</code>, <code>CHG-8812</code></td>
                <td>Onglet 3 — Auto-détection</td>
              </tr>
              <tr>
                <td><b>🔗 URLs &amp; SafeLinks</b></td>
                <td><code>https://nam12.safelinks.protection.outlook.com/...</code></td>
                <td>SafeLink → Onglet 3 · URL directe → Onglet 4</td>
              </tr>
              <tr>
                <td><b>🔑 JWT Tokens</b></td>
                <td><code>eyJhbGciOi...eyJ0aWQiOi...</code></td>
                <td>Onglet 3 — Inspecteur JWT / Entra</td>
              </tr>
              <tr>
                <td><b>⚠️ Error Codes</b></td>
                <td><code>AADSTS53003</code>, <code>0x80070005</code>, <code>5.7.1</code></td>
                <td>Onglet 6 — Erreurs &amp; Événements</td>
              </tr>
              <tr>
                <td><b>📋 Event IDs</b></td>
                <td><code>Event ID 4625</code>, <code>Event #4740</code></td>
                <td>Onglet 6 — Erreurs &amp; Événements</td>
              </tr>
            </table>
            <p class="hint">Les adresses IPv4 comme <code>10.5.1.1</code> sont protégées pour éviter de détecter <code>5.1.1</code> à tort comme un code NDR Exchange.</p>

            <h3>2. Bandeau Compagnie (Company Match Strip)</h3>
            <ul>
              <li><b>Client trouvé :</b> Affiche <code>Matched: Alpine Ski Resort [⭐ VIP]</code> avec <b>Assign to Ticket</b>, <b>Open 🏢</b> et <b>M365 ⚡</b>.</li>
              <li><b>Domaines personnels :</b> <code>gmail.com</code>, <code>outlook.com</code>, etc. sont ignorés automatiquement.</li>
              <li><b>Nouveau domaine d'affaires :</b> Affiche <b>+ Add Company</b> prérempli avec le domaine ou le tenant GUID.</li>
            </ul>

            <h3>3. Actions IA locales (Ollama)</h3>
            <p>Actives dès que la pastille indique <b>● Ollama Ready</b> (hors ligne, toutes les regex et tous les onglets hors ligne restent fonctionnels) :</p>
            <ul>
              <li><b>✨ AI Classify :</b> Attribue des rôles (<code>[Affected User]</code>, <code>[Suspicious Sender]</code>) et repère des hôtes/codes additionnels. La copie et l'insertion retirent toujours la balise <code>[Rôle]</code>.</li>
              <li><b>📸 Scan Clipboard :</b> Faites une capture avec <code>Win+Shift+S</code> puis cliquez pour lancer l'OCR visuel local (redimensionné à ≤ 1600 px) et fusionner les codes/UPN dans la liste.</li>
              <li><b>🔍 Explain Selected :</b> Explique l'erreur, l'Event ID ou le NDR sélectionné en tenant compte du contexte du billet.</li>
            </ul>

            <h3>4. Exemple concret</h3>
            <pre>Extrait du billet :
"bob@contoso.com a reçu un courriel de phish@bad.example (Event ID 4625, AADSTS53003)
 sur 10.20.30.40 — lien https://nam12.safelinks.protection.outlook.com/?url=https%3A%2F%2Fevil.example"

1. L'extraction instantanée repère courriel, Event ID, AADSTS53003, IPv4 et SafeLink.
2. Sélectionnez AADSTS53003 → "Open in Errors →" → causes et correctifs à l'onglet 6.
3. Sélectionnez le SafeLink → "Open in Decoders →" → URL réelle à l'onglet 3.
4. Sélectionnez bob@contoso.com → "☁️ Send UPN/GUID to M365 Target".</pre>

            <div class="tip"><b>Astuce :</b> Le sélecteur <b>Insert : EN / FR-CA</b> en haut choisit la langue des titres de résumés insérés dans le billet actif.</div>
            """,
        ),
    ),
    "generators": (
        (
            "IT Generators — Complete Guide",
            """
            <p>Combines <b>cryptographically secure offline generators</b> (always instant, zero network traffic) with <b>Local Ollama quick-draft helpers</b> tailored to the entity selected on Tab 1.</p>

            <h3>1. Instant IT Generators (100% Offline)</h3>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr>
                <th align="left">Generator</th>
                <th align="left">Behavior &amp; Guarantees</th>
                <th align="left">Sample Output</th>
              </tr>
              <tr>
                <td><b>Temp Password</b></td>
                <td>Length <code>8–64</code> (default <code>16</code>). Uses Python <code>secrets</code> CSPRNG; excludes ambiguous characters (<code>0/O</code>, <code>1/l/I</code>); always includes upper, lower, digit, and symbol (<code>@#$%!&amp;*?</code>).</td>
                <td><code>Kp9#mX2$qR7&amp;vN4@</code></td>
              </tr>
              <tr>
                <td><b>UUID v4</b></td>
                <td>Canonical lowercase RFC-4122 random GUID for app registrations, correlation IDs, or test objects.</td>
                <td><code>4f2e1c90-8b3a-4d12-9a11-7e5f22c910ab</code></td>
              </tr>
              <tr>
                <td><b>Local + UTC</b></td>
                <td>Prints your workstation's local timestamp side-by-side with ISO-8601 UTC so you can correlate directly with Entra Sign-In logs and Exchange Message Trace (always UTC).</td>
                <td><code>Local: 2026-12-25 12:15:00 EST | UTC: 2026-12-25T17:15:00Z</code></td>
              </tr>
            </table>
            <p class="hint">Click <b>🔐 New / 🆔 New / 🕒 Now</b> to regenerate, <b>📋</b> to copy, or <b>📥</b> to insert directly at your note caret.</p>

            <h3>2. AI Quick Drafts (Local Ollama)</h3>
            <ul>
              <li><b>Read-Only Command / KQL:</b> Choose <code>PowerShell</code>, <code>CMD</code>, or <code>KQL</code>, type a short goal, and click <b>💻 Generate</b>. Tab 1's currently selected entity is shown in the <b>Target:</b> chip and injected automatically into the prompt.</li>
              <li><b>Missing-Info Follow-Up:</b> Choose <code>EN</code> or <code>FR-CA</code> and click <b>💬 Draft Follow-Up</b>. Ollama reviews your active note and drafts a concise, polite message requesting only the missing triage details (timestamps, error screenshots, affected device, scope).</li>
            </ul>

            <h3>3. Example Goals for Read-Only Command Drafts</h3>
            <pre>PowerShell  → "check sign-in failures in the last 24h for this user"
PowerShell  → "inspect mailbox forwarding rules and archive status"
CMD         → "verify domain join and PRT token health"
KQL         → "find inbound phishing emails sent to this UPN in the last 7 days"</pre>

            <div class="tip"><b>Undo Tip:</b> Every <b>📥 Insert</b> wraps its insertion in a single edit block — pressing <code>Ctrl+Z</code> once in Main or Detached T-Notes reverts the entire inserted block cleanly.</div>
            """,
        ),
        (
            "Générateurs TI — Guide complet",
            """
            <p>Combine des <b>générateurs hors ligne cryptographiquement sûrs</b> (instantanés, sans réseau) avec des <b>assistants de rédaction Ollama local</b> liés à l'entité sélectionnée à l'onglet 1.</p>

            <h3>1. Générateurs TI instantanés (100 % hors ligne)</h3>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr>
                <th align="left">Générateur</th>
                <th align="left">Comportement et garanties</th>
                <th align="left">Exemple</th>
              </tr>
              <tr>
                <td><b>Temp Password</b></td>
                <td>Longueur <code>8–64</code> (défaut <code>16</code>). Utilise <code>secrets</code> CSPRNG; exclut les caractères ambigus (<code>0/O</code>, <code>1/l/I</code>); garantit majuscule, minuscule, chiffre et symbole (<code>@#$%!&amp;*?</code>).</td>
                <td><code>Kp9#mX2$qR7&amp;vN4@</code></td>
              </tr>
              <tr>
                <td><b>UUID v4</b></td>
                <td>GUID aléatoire RFC-4122 en minuscules pour corrélation ou objets de test.</td>
                <td><code>4f2e1c90-8b3a-4d12-9a11-7e5f22c910ab</code></td>
              </tr>
              <tr>
                <td><b>Local + UTC</b></td>
                <td>Affiche l'heure locale et UTC côte à côte pour corréler facilement avec les journaux Entra ID et Message Trace (toujours en UTC).</td>
                <td><code>Local: 2026-12-25 12:15:00 EST | UTC: 2026-12-25T17:15:00Z</code></td>
              </tr>
            </table>

            <h3>2. Brouillons IA rapides (Ollama local)</h3>
            <ul>
              <li><b>Read-Only Command / KQL :</b> Choisissez <code>PowerShell</code>, <code>CMD</code> ou <code>KQL</code>, entrez un objectif et cliquez sur <b>💻 Generate</b>. L'entité sélectionnée à l'onglet 1 apparaît dans la pastille <b>Target:</b> et est injectée automatiquement.</li>
              <li><b>Missing-Info Follow-Up :</b> Choisissez <code>EN</code> ou <code>FR-CA</code> puis cliquez sur <b>💬 Draft Follow-Up</b> pour rédiger une relance polie demandant uniquement les informations manquantes.</li>
            </ul>

            <h3>3. Exemples d'objectifs</h3>
            <pre>PowerShell  → "vérifier les échecs de connexion des dernières 24 h"
PowerShell  → "inspecter les règles de transfert de boîte aux lettres"
CMD         → "vérifier l'état de jonction Entra/AD et le PRT"
KQL         → "lister les courriels suspects reçus par cet UPN sur 7 jours"</pre>

            <div class="tip"><b>Astuce Annuler :</b> Chaque <b>📥 Insert</b> forme un seul bloc d'édition : un simple <code>Ctrl+Z</code> annule tout le texte inséré d'un coup.</div>
            """,
        ),
    ),
    "decoders": (
        (
            "Decoders & Token Inspector — Complete Guide",
            """
            <p>A <b>100% offline</b> inspection workbench for authentication tokens, encoded PowerShell commands, protected email links, directory timestamps, and file/text hashes. Sensitive tokens never leave your machine.</p>

            <h3>1. Mode Selector &amp; Input → Output Examples</h3>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr>
                <th align="left">Mode / Button</th>
                <th align="left">Sample Input</th>
                <th align="left">What It Produces</th>
              </tr>
              <tr>
                <td><b>Smart Auto-Detect</b></td>
                <td>Any JWT, SafeLink, Epoch, FILETIME, or Base64</td>
                <td>Automatically selects the right decoder (hashes plain text as fallback).</td>
              </tr>
              <tr>
                <td><b>Base64 (UTF-8)</b></td>
                <td><code>SGVsbG8gVC1Ob3Rlcw==</code> (padding optional)</td>
                <td><code>Hello T-Notes</code> (use <b>🔒 Encode</b> to reverse).</td>
              </tr>
              <tr>
                <td><b>PowerShell -EncodedCommand</b></td>
                <td><code>RwBlAHQALQBEAGEAdABlAA==</code> (UTF-16LE)</td>
                <td><code>Get-Date</code> (use <b>🔒 Encode</b> for <code>powershell.exe -EncodedCommand ...</code>).</td>
              </tr>
              <tr>
                <td><b>JWT / Entra Inspector</b></td>
                <td><code>Bearer eyJhbGciOi...</code> or raw 3-part JWT</td>
                <td>Header + payload JSON, Local/UTC <code>iat</code>/<code>nbf</code>/<code>exp</code>, <b>VALID / EXPIRED</b> badge, and highlighted <code>tid</code>, <code>oid</code>, <code>upn</code>, <code>appid</code>, <code>scp</code>, <code>roles</code>, <code>amr</code>.</td>
              </tr>
              <tr>
                <td><b>URL / SafeLinks Unwrapper</b></td>
                <td><code>https://nam12.safelinks.protection.outlook.com/?url=https%3A%2F%2Fexample.com</code></td>
                <td>Supports <b>Outlook SafeLinks</b>, <b>Proofpoint v2 &amp; v3</b>, <b>Mimecast</b>, <b>Google Redirect</b>, and percent-encoded URLs.</td>
              </tr>
              <tr>
                <td><b>🛡️ Defang / 🔓 Refang</b></td>
                <td><code>https://phish.example/a?u=bob@evil.com</code></td>
                <td><code>hxxps://phish[.]example/a?u=bob[@]evil[.]com</code> (ticket-safe IOC sharing).</td>
              </tr>
              <tr>
                <td><b>Timestamp Converter</b></td>
                <td><code>1700000000</code> · <code>133444736000000000</code> · <code>now</code></td>
                <td>Converts 10-digit Unix sec, 13-digit Unix ms, 18-digit AD FILETIME (<code>lastLogon</code>/<code>pwdLastSet</code>), ISO-8601, and AD sentinels <code>0</code> / <code>9223372036854775807</code> → <b>Never expires</b>.</td>
              </tr>
              <tr>
                <td><b>Hashes &amp; 📂 Hash File…</b></td>
                <td>Text or any local binary/script file</td>
                <td>Instant lowercase <code>SHA-256</code>, <code>SHA-1</code>, and <code>MD5</code> digests.</td>
              </tr>
            </table>

            <h3>2. Concrete Worked Example (Entra JWT + SafeLink)</h3>
            <pre>1. Paste an Outlook SafeLink → click "⚡ Decode / Run"
   Badge:  Outlook SafeLinks — Unwrapped Outlook SafeLinks
   Target: https://portal.example.com/reset?id=42

2. To share safely in a ticket, paste the unwrapped URL and click "🛡️ Defang":
   hxxps://portal[.]example[.]com/reset?id=42

3. Checking AD account expiration:
   Input:  9223372036854775807
   Output: Local: Never expires | Note: AD sentinel value</pre>

            <div class="tip"><b>Fast Workflow:</b> Click <b>📋 Paste</b> to paste from clipboard and decode in one step, or route any JWT/SafeLink straight from Tab 1 using <b>Open in Decoders →</b>.</div>
            """,
        ),
        (
            "Décodeurs & Jetons — Guide complet",
            """
            <p>Atelier <b>100 % hors ligne</b> pour inspecter jetons d'authentification, commandes PowerShell encodées, liens protégés, horodatages AD/Unix et empreintes. Aucune donnée ne quitte votre poste.</p>

            <h3>1. Modes et exemples entrée → sortie</h3>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr>
                <th align="left">Mode / Bouton</th>
                <th align="left">Exemple d'entrée</th>
                <th align="left">Résultat obtenu</th>
              </tr>
              <tr>
                <td><b>Smart Auto-Detect</b></td>
                <td>JWT, SafeLink, Epoch, FILETIME ou Base64</td>
                <td>Choisit le décodeur automatiquement (calcule les empreintes si texte brut).</td>
              </tr>
              <tr>
                <td><b>Base64 (UTF-8)</b></td>
                <td><code>SGVsbG8gVC1Ob3Rlcw==</code> (padding optionnel)</td>
                <td><code>Hello T-Notes</code> (<b>🔒 Encode</b> pour encoder).</td>
              </tr>
              <tr>
                <td><b>PowerShell -EncodedCommand</b></td>
                <td><code>RwBlAHQALQBEAGEAdABlAA==</code> (UTF-16LE)</td>
                <td><code>Get-Date</code> (<b>🔒 Encode</b> génère <code>powershell.exe -EncodedCommand ...</code>).</td>
              </tr>
              <tr>
                <td><b>JWT / Entra Inspector</b></td>
                <td><code>Bearer eyJhbGciOi...</code> ou JWT brut</td>
                <td>Header/payload JSON, <code>iat</code>/<code>nbf</code>/<code>exp</code> (Local + UTC), badge <b>VALID / EXPIRED</b> et claims clés (<code>tid</code>, <code>oid</code>, <code>upn</code>, <code>scp</code>, <code>roles</code>, <code>amr</code>).</td>
              </tr>
              <tr>
                <td><b>URL / SafeLinks Unwrapper</b></td>
                <td><code>https://nam12.safelinks.protection.outlook.com/?url=...</code></td>
                <td>Déballe <b>Outlook SafeLinks</b>, <b>Proofpoint v2/v3</b>, <b>Mimecast</b>, <b>Google Redirect</b> et l'encodage <code>%XX</code>.</td>
              </tr>
              <tr>
                <td><b>🛡️ Defang / 🔓 Refang</b></td>
                <td><code>https://phish.example/a?u=bob@evil.com</code></td>
                <td><code>hxxps://phish[.]example/a?u=bob[@]evil[.]com</code> (partage sécuritaire dans les billets).</td>
              </tr>
              <tr>
                <td><b>Timestamp Converter</b></td>
                <td><code>1700000000</code> · <code>133444736000000000</code> · <code>now</code></td>
                <td>Convertit Epoch s/ms, FILETIME AD 18 chiffres (<code>lastLogon</code>/<code>pwdLastSet</code>), ISO-8601 et les valeurs AD <code>0</code> / <code>9223372036854775807</code> → <b>Never expires</b>.</td>
              </tr>
              <tr>
                <td><b>Hashes &amp; 📂 Hash File…</b></td>
                <td>Texte ou fichier local</td>
                <td>Empreintes <code>SHA-256</code>, <code>SHA-1</code> et <code>MD5</code>.</td>
              </tr>
            </table>

            <h3>2. Exemple concret</h3>
            <pre>1. Collez un SafeLink → cliquez sur "⚡ Decode / Run"
   Target: https://portal.example.com/reset?id=42

2. Neutralisez-le pour le billet avec "🛡️ Defang" :
   hxxps://portal[.]example[.]com/reset?id=42

3. Vérifiez une expiration AD :
   Entrée : 9223372036854775807
   Sortie : Never expires (valeur sentinelle AD)</pre>

            <div class="tip"><b>Gain de temps :</b> <b>📋 Paste</b> colle et décode en un seul clic. Depuis l'onglet 1, un JWT ou SafeLink s'ouvre ici via <b>Open in Decoders →</b>.</div>
            """,
        ),
    ),
    "network": (
        (
            "Network, Subnet & DNS — Complete Guide",
            """
            <p>Pairs instant <b>offline IPv4/CIDR &amp; MAC calculators</b> on the left with validated, non-blocking <b>live read-only probes</b> on the right (DNS, TCP port, ICMP ping).</p>

            <h3>1. Offline Calculators (Zero Network Traffic)</h3>
            <ul>
              <li><b>IPv4 / CIDR Subnet Calculator:</b> Updates as you type. Supports CIDR, dotted mask, or bare IP (defaults to <code>/24</code>), including <code>/31</code> (RFC 3021 point-to-point, 2 usable) and <code>/32</code> (single host). Shows network, broadcast, mask, wildcard mask, usable range, binary mask, class, and scope (<code>Private RFC 1918</code>, <code>CGNAT RFC 6598</code>, <code>Link-Local / APIPA</code>, <code>Loopback</code>, or <code>Public</code>).</li>
              <li><b>MAC Address Normalizer:</b> Accepts colons, hyphens, Cisco dots, or bare 12 hex digits and outputs all 4 formats plus <b>OUI prefix</b>, <b>Unicast/Multicast</b>, and <b>UAA/LAA</b> (LAA often flags randomized mobile/Wi-Fi MACs!).</li>
            </ul>
            <pre>Subnet examples:
  192.168.10.42/24           → Network 192.168.10.0 · Usable .1–.254 (254)
  10.0.0.5 255.255.252.0     → /22 · Usable 10.0.0.1–10.0.3.254 (1022)
  100.64.10.5/24             → CGNAT / Shared Address (RFC 6598)
  10.1.1.0/31                → RFC 3021 point-to-point (2 usable)

MAC example:
  aabb.ccdd.eeff → AA:BB:CC:DD:EE:FF | AA-BB-CC-DD-EE-FF | OUI AA:BB:CC | Unicast, LAA</pre>

            <h3>2. Live Read-Only Probes (Non-Blocking)</h3>
            <p>All targets pass strict RFC-1123 hostname / IP / port validation (pasting a full URL extracts the host automatically; shell metacharacters are rejected) and execute on a background thread with <b>⏹ Cancel</b> support:</p>
            <ul>
              <li><b>🔍 DNS Lookup:</b> Supports <code>A</code>, <code>AAAA</code>, <code>MX</code>, <code>TXT</code>, <code>SPF</code> (filters <code>v=spf1</code>), <code>DMARC</code> (auto-queries <code>_dmarc.&lt;domain&gt;</code>), <code>DKIM</code> (auto-queries <code>&lt;selector&gt;._domainkey.&lt;domain&gt;</code>, default <code>selector1</code>), <code>CNAME</code>, <code>NS</code>, and <code>PTR</code>.</li>
              <li><b>🔌 Check Port:</b> Performs a bounded TCP connect and prints <code>OPEN (XX.X ms)</code> or <code>CLOSED / UNREACHABLE</code>.</li>
              <li><b>📡 Ping (4x):</b> Sends 4 bounded ICMP echo requests and parses both English and French Windows ping output into sent/received/loss% and min/avg/max RTT.</li>
            </ul>

            <h3>3. Quick Port Reference</h3>
            <table width="100%" cellspacing="0" cellpadding="4">
              <tr><th align="left">Port</th><th align="left">Service</th><th align="left">Port</th><th align="left">Service</th><th align="left">Port</th><th align="left">Service</th></tr>
              <tr><td><code>22</code></td><td>SSH / SFTP</td><td><code>80</code></td><td>HTTP</td><td><code>587</code></td><td>SMTP Submission</td></tr>
              <tr><td><code>25</code></td><td>SMTP Relay</td><td><code>443</code></td><td>HTTPS / Graph / M365</td><td><code>3389</code></td><td>RDP</td></tr>
              <tr><td><code>53</code></td><td>DNS</td><td><code>445</code></td><td>SMB / SYSVOL</td><td><code>5985</code></td><td>WinRM (HTTP)</td></tr>
            </table>

            <div class="tip"><b>Tip:</b> Click <b>📥 Insert Summary</b> on any calculator or probe card to append a clean, timestamp-free block directly into your ticket in EN or FR-CA.</div>
            """,
        ),
        (
            "Réseau, Sous-réseau & DNS — Guide complet",
            """
            <p>Réunit à gauche des <b>calculateurs hors ligne IPv4/CIDR et MAC</b> et à droite des <b>tests locaux en lecture seule</b> (DNS, port TCP, ping ICMP) exécutés sans bloquer l'interface.</p>

            <h3>1. Calculateurs hors ligne (sans trafic réseau)</h3>
            <ul>
              <li><b>Calculateur IPv4 / CIDR :</b> Mise à jour en direct. Accepte CIDR, masque pointé ou IP simple (<code>/24</code> par défaut), y compris <code>/31</code> (RFC 3021) et <code>/32</code>. Affiche réseau, diffusion, masque, masque générique, plage utile, binaire, classe et portée (<code>RFC 1918</code>, <code>CGNAT</code>, <code>APIPA</code>, <code>Public</code>).</li>
              <li><b>Normaliseur MAC :</b> Accepte <code>:</code>, <code>-</code>, format Cisco ou 12 hex bruts et indique <b>OUI</b>, <b>Unicast/Multicast</b> et <b>LAA</b> (souvent une adresse Wi-Fi aléatoire!).</li>
            </ul>
            <pre>Exemples sous-réseau :
  192.168.10.42/24           → Réseau 192.168.10.0 · Plage .1–.254 (254)
  10.0.0.5 255.255.252.0     → /22 · Plage 10.0.0.1–10.0.3.254 (1022)
  100.64.10.5/24             → CGNAT (RFC 6598)

Exemple MAC :
  aabb.ccdd.eeff → AA:BB:CC:DD:EE:FF | AA-BB-CC-DD-EE-FF | OUI AA:BB:CC | Unicast, LAA</pre>

            <h3>2. Tests locaux en lecture seule (asynchrones)</h3>
            <p>Validation stricte RFC-1123 des hôtes/IP/ports (si vous collez une URL, le nom d'hôte est extrait automatiquement) et bouton <b>⏹ Cancel</b> :</p>
            <ul>
              <li><b>🔍 DNS Lookup :</b> <code>A</code>, <code>AAAA</code>, <code>MX</code>, <code>TXT</code>, <code>SPF</code> (filtre <code>v=spf1</code>), <code>DMARC</code> (interroge <code>_dmarc.&lt;domaine&gt;</code>), <code>DKIM</code> (interroge <code>&lt;sélecteur&gt;._domainkey.&lt;domaine&gt;</code>, défaut <code>selector1</code>), <code>CNAME</code>, <code>NS</code> et <code>PTR</code>.</li>
              <li><b>🔌 Check Port :</b> Test TCP rapide affichant <code>OPEN (XX.X ms)</code> ou <code>CLOSED / UNREACHABLE</code>.</li>
              <li><b>📡 Ping (4x) :</b> 4 paquets ICMP avec analyse des sorties Windows en anglais et en français (perte % et RTT min/moy/max).</li>
            </ul>

            <h3>3. Aide-mémoire des ports rapides</h3>
            <table width="100%" cellspacing="0" cellpadding="4">
              <tr><th align="left">Port</th><th align="left">Service</th><th align="left">Port</th><th align="left">Service</th><th align="left">Port</th><th align="left">Service</th></tr>
              <tr><td><code>22</code></td><td>SSH / SFTP</td><td><code>80</code></td><td>HTTP</td><td><code>587</code></td><td>SMTP Soumission</td></tr>
              <tr><td><code>25</code></td><td>SMTP Relais</td><td><code>443</code></td><td>HTTPS / M365</td><td><code>3389</code></td><td>RDP</td></tr>
              <tr><td><code>53</code></td><td>DNS</td><td><code>445</code></td><td>SMB / SYSVOL</td><td><code>5985</code></td><td>WinRM (HTTP)</td></tr>
            </table>

            <div class="tip"><b>Astuce :</b> Cliquez sur <b>📥 Insert Summary</b> pour coller un résumé propre EN ou FR-CA dans votre billet.</div>
            """,
        ),
    ),
    "mail_headers": (
        (
            "Email Header Analyzer — Complete Guide",
            """
            <p>A <b>100% offline</b> forensic parser for raw RFC-5322 email headers from Exchange Online, Classic/New Outlook, and Gmail. Great for diagnosing delayed mail, spoofing/phishing, and SPF/DKIM/DMARC failures.</p>

            <h3>1. How to Grab Raw Headers</h3>
            <ul>
              <li><b>Classic Outlook:</b> Open message → <i>File → Properties → Internet headers</i> → select all &amp; copy.</li>
              <li><b>New Outlook / OWA:</b> Open message → <code>⋯</code> → <i>View → View message details</i> → copy all.</li>
              <li><b>Gmail:</b> Open message → <code>⋮</code> → <i>Show original</i> → <i>Copy to clipboard</i>.</li>
            </ul>

            <h3>2. Reading Verdicts, Antispam &amp; Spoofing Alerts</h3>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr>
                <th align="left">Field / Pill</th>
                <th align="left">What It Means</th>
              </tr>
              <tr>
                <td><b>SPF / DKIM / DMARC / ARC</b></td>
                <td>Green = <code>PASS</code> · Red = <code>FAIL</code> / <code>SOFTFAIL</code> / <code>PERMERROR</code> · Amber = <code>NEUTRAL</code> / <code>NONE</code> / <code>TEMPERROR</code>.</td>
              </tr>
              <tr>
                <td><b>CompAuth</b></td>
                <td>Microsoft 365 composite authentication result summarizing SPF + DKIM + DMARC alignment.</td>
              </tr>
              <tr>
                <td><b>SCL / BCL / SFV / CIP</b></td>
                <td>From <code>X-Forefront-Antispam-Report</code>: <b>SCL</b> (Spam Confidence Level: 5–6 spam, 9 high-confidence), <b>BCL</b> (Bulk), <b>SFV</b> (Filter Verdict e.g. <code>SPM</code>, <code>NSPM</code>, <code>SKS</code>), <b>CIP</b> (originating IP).</td>
              </tr>
              <tr>
                <td><b>⚠️ Spoofing Alert</b></td>
                <td>Flags domain mismatches between <code>From</code> vs <code>Return-Path</code> (ignoring parent/subdomain pairs) or <code>From</code> vs <code>Reply-To</code>.</td>
              </tr>
            </table>

            <h3>3. Sample Header Snippet &amp; Hop Delay Colors</h3>
            <pre>Received: from edge2.outlook.com by mbx.contoso.com with ESMTPS; Mon, 01 Jun 2026 12:01:30 +0000
Received: from mail.sender.example by edge1.outlook.com with ESMTPS; Mon, 01 Jun 2026 12:00:00 +0000
Authentication-Results: spf=pass dkim=fail dmarc=fail compauth=fail arc=none
X-Forefront-Antispam-Report: CIP:203.0.113.10;CTRY:US;SCL:5;BCL:0;SFV:SPM
From: CEO &lt;ceo@contoso.com&gt;
Return-Path: &lt;bounce@spoof.example&gt;
Reply-To: attacker@evil.example</pre>
            <ul>
              <li>Hops are sorted <b>chronologically</b> (oldest sender → final mailbox).</li>
              <li><b>Delay Δ</b> highlights slow relays automatically: <b>Amber ≥ 10.0s</b>, <b>Red ≥ 60.0s</b> (in the example above, hop #2 is highlighted red at <code>+90.0s</code>).</li>
            </ul>

            <div class="tip"><b>Follow-Up Action:</b> After analysis, click <b>🌐 Check Sender / IP in Network Tab</b> to jump directly to Tab 4 with the originating <code>CIP</code> IP or sender domain pre-filled for PTR/SPF/DMARC/Ping checks.</div>
            """,
        ),
        (
            "Analyseur d'en-têtes — Guide complet",
            """
            <p>Analyseur forensique <b>100 % hors ligne</b> pour les en-têtes RFC-5322 provenant d'Exchange Online, Outlook et Gmail. Idéal pour diagnostiquer retards, hameçonnage, usurpation et échecs SPF/DKIM/DMARC.</p>

            <h3>1. Comment copier les en-têtes bruts</h3>
            <ul>
              <li><b>Outlook classique :</b> Ouvrez le message → <i>Fichier → Propriétés → En-têtes Internet</i> → tout sélectionner et copier.</li>
              <li><b>Nouvel Outlook / OWA :</b> <code>⋯</code> → <i>Affichage → Afficher les détails du message</i> → copier.</li>
              <li><b>Gmail :</b> <code>⋮</code> → <i>Afficher l'original</i> → <i>Copier dans le presse-papiers</i>.</li>
            </ul>

            <h3>2. Comprendre les verdicts et alertes</h3>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr>
                <th align="left">Champ / Pastille</th>
                <th align="left">Signification</th>
              </tr>
              <tr>
                <td><b>SPF / DKIM / DMARC / ARC</b></td>
                <td>Vert = <code>PASS</code> · Rouge = <code>FAIL</code> / <code>SOFTFAIL</code> / <code>PERMERROR</code> · Ambre = <code>NEUTRAL</code> / <code>NONE</code> / <code>TEMPERROR</code>.</td>
              </tr>
              <tr>
                <td><b>CompAuth</b></td>
                <td>Verdict global Microsoft 365 combinant SPF, DKIM et l'alignement DMARC.</td>
              </tr>
              <tr>
                <td><b>SCL / BCL / SFV / CIP</b></td>
                <td>Extrait de <code>X-Forefront-Antispam-Report</code> : <b>SCL</b> (5–6 pourriel, 9 élevé), <b>BCL</b> (courriel en masse), <b>SFV</b> (verdict filtre), <b>CIP</b> (IP d'origine).</td>
              </tr>
              <tr>
                <td><b>⚠️ Alerte d'usurpation</b></td>
                <td>Détecte les écarts de domaine entre <code>From</code> et <code>Return-Path</code> ou <code>Reply-To</code>.</td>
              </tr>
            </table>

            <h3>3. Exemple et codes couleur de délai</h3>
            <pre>Received: from edge2.outlook.com by mbx.contoso.com with ESMTPS; Mon, 01 Jun 2026 12:01:30 +0000
Received: from mail.sender.example by edge1.outlook.com with ESMTPS; Mon, 01 Jun 2026 12:00:00 +0000
Authentication-Results: spf=pass dkim=fail dmarc=fail compauth=fail arc=none
X-Forefront-Antispam-Report: CIP:203.0.113.10;CTRY:US;SCL:5;BCL:0;SFV:SPM
From: CEO &lt;ceo@contoso.com&gt;
Return-Path: &lt;bounce@spoof.example&gt;
Reply-To: attacker@evil.example</pre>
            <ul>
              <li>Les sauts sont triés en ordre <b>chronologique</b> (expéditeur initial → boîte finale).</li>
              <li><b>Delay Δ</b> colore les relais lents : <b>Ambre ≥ 10,0 s</b>, <b>Rouge ≥ 60,0 s</b> (saut #2 à <code>+90.0s</code> ci-dessus).</li>
            </ul>

            <div class="tip"><b>Étape suivante :</b> Cliquez sur <b>🌐 Check Sender / IP in Network Tab</b> pour vérifier immédiatement l'IP <code>CIP</code> ou le domaine expéditeur à l'onglet 4.</div>
            """,
        ),
    ),
    "error_codes": (
        (
            "Error & Event Lookup — Complete Guide",
            """
            <p>Instant, zero-latency <b>offline reference</b> covering 80+ high-frequency MSP/M365/Windows error codes, Exchange NDRs, Security/System Event IDs, and HTTP statuses — with an optional <b>Local Ollama fallback</b> for rare or unlisted codes.</p>

            <h3>1. Categories &amp; High-Frequency Examples</h3>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr>
                <th align="left">Category</th>
                <th align="left">Sample Codes</th>
                <th align="left">Example Keyword Queries</th>
              </tr>
              <tr>
                <td><b>Entra / AADSTS</b></td>
                <td><code>AADSTS50053</code>, <code>50076</code>, <code>53003</code>, <code>7000215</code>, <code>90002</code></td>
                <td><code>lockout</code>, <code>mfa</code>, <code>consent</code>, <code>secret</code></td>
              </tr>
              <tr>
                <td><b>Windows / Intune</b></td>
                <td><code>0x80070005</code>, <code>0x80090016</code>, <code>0x80180014</code>, <code>0xC000006A</code>, <code>0xC0000234</code></td>
                <td><code>tpm</code>, <code>mdm</code>, <code>logon</code>, <code>rollback</code></td>
              </tr>
              <tr>
                <td><b>Exchange / SMTP</b></td>
                <td><code>5.1.10</code>, <code>5.2.2</code>, <code>5.7.23</code>, <code>5.7.51</code>, <code>5.7.515</code></td>
                <td><code>quota</code>, <code>spf</code>, <code>dmarc</code>, <code>forward</code>, <code>loop</code></td>
              </tr>
              <tr>
                <td><b>Event ID</b></td>
                <td><code>4625</code>, <code>4740</code>, <code>4771</code>, <code>41</code>, <code>1058</code>, <code>1129</code></td>
                <td><code>kerberos</code>, <code>gpo</code>, <code>bsod</code>, <code>dns</code></td>
              </tr>
              <tr>
                <td><b>HTTP</b></td>
                <td><code>401</code>, <code>403</code>, <code>429</code>, <code>502</code>, <code>503</code>, <code>504</code></td>
                <td><code>throttle</code>, <code>rbac</code>, <code>timeout</code>, <code>outage</code></td>
              </tr>
            </table>

            <h3>2. Search &amp; Fallback Workflow</h3>
            <ul>
              <li><b>Exact &amp; prefix matches always rank first</b> — typing <code>4625</code> or <code>Event ID 4625</code> jumps straight to Event 4625.</li>
              <li><b>Keyword search</b> scans title, meaning, common causes, recommended fixes, and tags.</li>
              <li><b>Rare or unlisted code?</b> Click <b>✨ Ask Local Ollama</b> (active when Ollama is online) — Quick-Tools jumps to Tab 1, adds the code, and runs <b>🔍 Explain Selected</b> automatically.</li>
              <li><b>Bilingual Insert:</b> Switch the top-bar <b>Insert: EN / FR-CA</b> dropdown to format inserted headings in English or French.</li>
            </ul>

            <pre>Example search:  "5.7.515"
Output inserted:
  [5.7.515 — DMARC Authentication Required] (Exchange / SMTP)
  Meaning: Receiver rejected message due to missing/failing SPF+DKIM+DMARC.
  Likely Causes: - Missing DKIM CNAMEs or DMARC TXT  - Unaligned From domain
  Recommended Checks / Fixes: - Check DMARC &amp; DKIM in Network tab ...</pre>

            <div class="tip"><b>Cross-Tab Link:</b> Many Exchange/DNS error entries point straight back to Tab 4 (Network &amp; DNS) to confirm SPF, DKIM, DMARC, or port 25/443 reachability.</div>
            """,
        ),
        (
            "Erreurs & Événements — Guide complet",
            """
            <p><b>Référence hors ligne instantanée</b> regroupant plus de 80 codes d'erreur MSP/M365/Windows, NDR Exchange, Event ID Windows et codes HTTP — avec <b>relais Ollama local</b> pour les codes rares ou absents.</p>

            <h3>1. Catégories et exemples fréquents</h3>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr>
                <th align="left">Catégorie</th>
                <th align="left">Exemples de codes</th>
                <th align="left">Mots-clés utiles</th>
              </tr>
              <tr>
                <td><b>Entra / AADSTS</b></td>
                <td><code>AADSTS50053</code>, <code>50076</code>, <code>53003</code>, <code>7000215</code>, <code>90002</code></td>
                <td><code>lockout</code>, <code>mfa</code>, <code>consent</code>, <code>secret</code></td>
              </tr>
              <tr>
                <td><b>Windows / Intune</b></td>
                <td><code>0x80070005</code>, <code>0x80090016</code>, <code>0x80180014</code>, <code>0xC000006A</code>, <code>0xC0000234</code></td>
                <td><code>tpm</code>, <code>mdm</code>, <code>logon</code>, <code>rollback</code></td>
              </tr>
              <tr>
                <td><b>Exchange / SMTP</b></td>
                <td><code>5.1.10</code>, <code>5.2.2</code>, <code>5.7.23</code>, <code>5.7.51</code>, <code>5.7.515</code></td>
                <td><code>quota</code>, <code>spf</code>, <code>dmarc</code>, <code>forward</code>, <code>loop</code></td>
              </tr>
              <tr>
                <td><b>Event ID</b></td>
                <td><code>4625</code>, <code>4740</code>, <code>4771</code>, <code>41</code>, <code>1058</code>, <code>1129</code></td>
                <td><code>kerberos</code>, <code>gpo</code>, <code>bsod</code>, <code>dns</code></td>
              </tr>
              <tr>
                <td><b>HTTP</b></td>
                <td><code>401</code>, <code>403</code>, <code>429</code>, <code>502</code>, <code>503</code>, <code>504</code></td>
                <td><code>throttle</code>, <code>rbac</code>, <code>timeout</code>, <code>outage</code></td>
              </tr>
            </table>

            <h3>2. Recherche et relais Ollama</h3>
            <ul>
              <li><b>Les correspondances exactes apparaissent en premier</b> (ex. <code>4625</code> ou <code>Event ID 4625</code>).</li>
              <li><b>La recherche par mot-clé</b> parcourt le titre, la signification, les causes, les solutions et les tags.</li>
              <li><b>Code absent ?</b> Cliquez sur <b>✨ Ask Local Ollama</b> (si Ollama est en ligne) pour lancer l'analyse automatique à l'onglet 1.</li>
              <li><b>Insertion bilingue :</b> Utilisez <b>Insert : EN / FR-CA</b> pour insérer les libellés en français ou en anglais.</li>
            </ul>

            <pre>Exemple : recherche "5.7.515"
Sortie insérée :
  [5.7.515 — DMARC Authentication Required] (Exchange / SMTP)
  Signification : ...
  Causes fréquentes : ...
  Actions recommandées : ...</pre>

            <div class="tip"><b>Astuce :</b> Plusieurs erreurs Exchange/DNS recommandent de valider SPF, DKIM, DMARC ou les ports 25/443 directement dans l'onglet 4 (Réseau &amp; DNS).</div>
            """,
        ),
    ),
    "commands": (
        (
            "Read-Only Command Library — Complete Guide",
            """
            <p>A searchable library of <b>60+ strictly read-only</b> PowerShell, CMD, and Defender KQL diagnostics plus your own persistent custom commands. <b>Safety guarantee:</b> T-Notes is strictly copy/insert only and <b>never executes</b> these commands.</p>

            <h3>1. Live Placeholder Substitution</h3>
            <p>The 5 editable fields along the top auto-fill from Tab 1's detected entities (and never overwrite values you edit manually). Every command preview updates live as you type:</p>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr>
                <th align="left">Placeholder</th>
                <th align="left">Example Value</th>
                <th align="left">Rendered Example</th>
              </tr>
              <tr>
                <td><code>{UPN}</code></td>
                <td><code>alice@contoso.com</code></td>
                <td><code>Get-MgUser -UserId 'alice@contoso.com' -Property ...</code></td>
              </tr>
              <tr>
                <td><code>{GUID}</code></td>
                <td><code>11111111-2222-...</code></td>
                <td><code>Get-MgUser -UserId '11111111-2222-...'</code></td>
              </tr>
              <tr>
                <td><code>{IP}</code></td>
                <td><code>203.0.113.10</code></td>
                <td><code>Test-NetConnection -ComputerName '203.0.113.10' -TraceRoute</code></td>
              </tr>
              <tr>
                <td><code>{HOSTNAME}</code></td>
                <td><code>WS-MTL-04</code></td>
                <td><code>Get-ADComputer -Identity 'WS-MTL-04' -Properties ...</code></td>
              </tr>
              <tr>
                <td><code>{DOMAIN}</code></td>
                <td><code>contoso.com</code></td>
                <td><code>Resolve-DnsName -Name '_dmarc.contoso.com' -Type TXT</code></td>
              </tr>
            </table>

            <h3>2. Filtering &amp; Built-In Categories</h3>
            <p>Combine the search box with the <b>Category</b> and <b>Shell</b> (<code>PowerShell</code> / <code>CMD</code> / <code>KQL</code>) dropdowns to find commands across:</p>
            <ul>
              <li><b>Entra / M365</b> (user profile, licenses, MFA methods, sign-ins, CA policies, risky users)</li>
              <li><b>Exchange Online</b> (mailbox summary, inbox forwarding rules, permissions, message trace, DKIM)</li>
              <li><b>Active Directory</b> (lockouts, DC health <code>dcdiag /q</code>, <code>repadmin /replsummary</code>, <code>gpresult</code>)</li>
              <li><b>Intune / Endpoint</b> (compliance, <code>dsregcmd /status</code>, BitLocker, installed apps)</li>
              <li><b>Windows Local &amp; Events</b> (Events <code>4625</code>/<code>4740</code>/<code>41</code>/<code>6008</code>/<code>1000</code>, stopped services, expiring certs, disk)</li>
              <li><b>Network &amp; DNS</b> (<code>ipconfig /all</code>, <code>Test-NetConnection</code>, MX/SPF/DMARC/DKIM, listening ports, proxy)</li>
              <li><b>Defender KQL</b> (failed sign-ins, inbound email, SafeLinks clicks, device IP/logon hunts, alerts)</li>
            </ul>

            <h3>3. Managing Personal Custom Commands (<code>★</code>)</h3>
            <ul>
              <li>Click <b>➕ Add Custom</b> to create a new template using <code>{UPN}</code>, <code>{GUID}</code>, <code>{IP}</code>, <code>{HOSTNAME}</code>, or <code>{DOMAIN}</code>.</li>
              <li>Custom commands appear first with a <b>★</b> star and under the <b>Custom</b> category filter. Select one to enable <b>✏️ Edit Custom</b> and <b>🗑️ Delete Custom</b>.</li>
              <li>Changes persist automatically via T-Notes settings and stay synced across both <b>Main T-Notes</b> and <b>Detached Ticket Windows</b>.</li>
            </ul>

            <pre>Sample Custom KQL Template:
  DeviceFileEvents
  | where Timestamp &gt; ago(24h)
  | where DeviceName has '{HOSTNAME}'
  | take 25</pre>

            <div class="tip"><b>Note Insert Format:</b> <b>📥 Insert into Note</b> prefixes the rendered command with a clean comment header (e.g. <code># Get Mailbox Summary (PowerShell — Read-Only Command)</code>) in EN or FR-CA.</div>
            """,
        ),
        (
            "Bibliothèque de commandes — Guide complet",
            """
            <p>Bibliothèque consultable de <b>plus de 60 commandes en lecture seule</b> (PowerShell, CMD et Defender KQL) plus vos commandes personnelles. <b>Garantie de sécurité :</b> T-Notes permet uniquement de copier ou insérer et n'<b>exécute jamais</b> ces commandes.</p>

            <h3>1. Remplacement en direct des variables</h3>
            <p>Les 5 champs en haut se préremplissent depuis l'onglet 1 (sans écraser vos modifications manuelles) et mettent l'aperçu à jour instantanément :</p>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr>
                <th align="left">Variable</th>
                <th align="left">Exemple</th>
                <th align="left">Aperçu rendu</th>
              </tr>
              <tr>
                <td><code>{UPN}</code></td>
                <td><code>alice@contoso.com</code></td>
                <td><code>Get-MgUser -UserId 'alice@contoso.com' -Property ...</code></td>
              </tr>
              <tr>
                <td><code>{GUID}</code></td>
                <td><code>11111111-2222-...</code></td>
                <td><code>Get-MgUser -UserId '11111111-2222-...'</code></td>
              </tr>
              <tr>
                <td><code>{IP}</code></td>
                <td><code>203.0.113.10</code></td>
                <td><code>Test-NetConnection -ComputerName '203.0.113.10' -TraceRoute</code></td>
              </tr>
              <tr>
                <td><code>{HOSTNAME}</code></td>
                <td><code>WS-MTL-04</code></td>
                <td><code>Get-ADComputer -Identity 'WS-MTL-04' -Properties ...</code></td>
              </tr>
              <tr>
                <td><code>{DOMAIN}</code></td>
                <td><code>contoso.com</code></td>
                <td><code>Resolve-DnsName -Name '_dmarc.contoso.com' -Type TXT</code></td>
              </tr>
            </table>

            <h3>2. Filtres et catégories incluses</h3>
            <ul>
              <li><b>Entra / M365</b> (profil, licences, méthodes MFA, connexions, stratégies CA, utilisateurs à risque)</li>
              <li><b>Exchange Online</b> (boîte aux lettres, règles de transfert, permissions, trace de messages, DKIM)</li>
              <li><b>Active Directory</b> (verrouillages, <code>dcdiag /q</code>, <code>repadmin /replsummary</code>, <code>gpresult</code>)</li>
              <li><b>Intune / Endpoint</b> (conformité, <code>dsregcmd /status</code>, BitLocker, applications installées)</li>
              <li><b>Windows Local &amp; Events</b> (Event ID <code>4625</code>/<code>4740</code>/<code>41</code>/<code>6008</code>/<code>1000</code>, services arrêtés, certificats, disques)</li>
              <li><b>Network &amp; DNS</b> (<code>ipconfig /all</code>, <code>Test-NetConnection</code>, MX/SPF/DMARC/DKIM, ports à l'écoute, proxy)</li>
              <li><b>Defender KQL</b> (échecs de connexion, courriels entrants, clics SafeLinks, connexions IP, alertes)</li>
            </ul>

            <h3>3. Commandes personnelles (<code>★</code>)</h3>
            <ul>
              <li>Cliquez sur <b>➕ Add Custom</b> pour enregistrer vos propres modèles utilisant <code>{UPN}</code>, <code>{GUID}</code>, <code>{IP}</code>, <code>{HOSTNAME}</code> ou <code>{DOMAIN}</code>.</li>
              <li>Vos commandes apparaissent en tête avec une étoile <b>★</b> et dans la catégorie <b>Custom</b>; sélectionnez-en une pour activer <b>✏️ Edit Custom</b> et <b>🗑️ Delete Custom</b>.</li>
              <li>Persistées automatiquement dans les préférences T-Notes et synchronisées entre <b>Main T-Notes</b> et les fenêtres <b>Detached</b>.</li>
            </ul>

            <pre>Exemple de modèle KQL personnalisé :
  DeviceFileEvents
  | where Timestamp &gt; ago(24h)
  | where DeviceName has '{HOSTNAME}'
  | take 25</pre>

            <div class="tip"><b>Insertion dans le billet :</b> <b>📥 Insert into Note</b> ajoute un en-tête commentaire propre (ex. <code># Get Mailbox Summary (PowerShell — Commande en lecture seule)</code>) selon la langue choisie.</div>
            """,
        ),
    ),
    "dictionary": (
        (
            "📚Dictionary — Complete Guide",
            """
            <p>A <b>100% offline</b> deep-dive reference covering <b>130+ technical terms, protocols, email headers, JWT claims, error prefixes, and abbreviations</b> audited directly from every Tech Quick-Tools tab.</p>

            <h3>1. Dictionary Categories</h3>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr><th align="left">Category</th><th align="left">What It Covers</th></tr>
              <tr><td><b>Identity &amp; Entra / M365</b></td><td><code>UPN</code>, <code>GUID</code>, <code>tid</code>, <code>oid</code>, <code>AADSTS</code>, <code>CA</code>, <code>MFA</code>, <code>TOTP</code>, <code>FIDO2</code>, <code>TAP</code>, <code>SSO</code>, <code>PRT</code>, <code>PHS</code>, <code>B2B</code>, <code>RBAC</code>, <code>OAuth 2.0</code>, <code>JWT</code> claims</td></tr>
              <tr><td><b>Email, Exchange &amp; Security</b></td><td><code>EXO</code>, <code>EOP</code>, <code>OWA</code>, <code>OST</code>, <code>DL</code>, <code>SMTP</code>/<code>ESMTPS</code>, <code>NDR</code>, <code>DBEB</code>, <code>SPF</code>, <code>DKIM</code>, <code>DMARC</code>, <code>ARC</code>, <code>CompAuth</code>, <code>SCL</code>, <code>BCL</code>, <code>SFV</code>, <code>CIP</code>, SafeLinks</td></tr>
              <tr><td><b>Networking &amp; DNS</b></td><td><code>CIDR</code>, Wildcard Masks, <code>RFC 1918</code>, <code>CGNAT</code>, <code>APIPA</code>, <code>/31</code>, <code>MAC</code>, <code>OUI</code>, <code>UAA/LAA</code>, <code>DNS</code> records, <code>TTL</code>, <code>DHCP</code>, <code>ICMP</code>, <code>RTT</code>, <code>TCP/UDP</code>, <code>SMB</code>, <code>RPC</code>, <code>WinRM</code>, <code>WinHTTP</code>, <code>NTP</code>, <code>TLS</code></td></tr>
              <tr><td><b>Active Directory &amp; Windows</b></td><td><code>AD</code>, <code>PDC</code>, <code>GPO</code>/<code>RSOP</code>, <code>SYSVOL</code>/<code>DFSR</code>, <code>Kerberos</code>, <code>TGT</code>, <code>TGS</code>, <code>SPN</code>, <code>NTLM</code>, <code>SID</code>, <code>SAM</code>, <code>UNC</code>, <code>HRESULT</code>, <code>NTSTATUS</code>, <code>Event ID</code>, <code>Logon Type</code>, <code>CBS</code>, <code>WSUS</code></td></tr>
              <tr><td><b>Endpoint, Intune &amp; Cloud</b></td><td><code>MDM</code>, <code>IME</code>, <code>Autopilot</code>, <code>dsregcmd</code>, <code>TPM</code>/<code>NGC</code>, <code>BitLocker</code>, <code>SCCM</code>, <code>RDS</code>, <code>IIS</code>/<code>ARR</code>, <code>WAF</code>, <code>REST</code>, <code>HTTP 4xx/5xx</code>, <code>JSON</code>/<code>XML</code></td></tr>
              <tr><td><b>Encoding, Crypto &amp; SecOps</b></td><td><code>Base64</code>, <code>UTF-16LE</code>, <code>SHA-256</code>/<code>MD5</code>, <code>CSPRNG</code>, <code>IOC</code>, <code>Defang</code>, <code>BEC</code>, <code>C2</code>, <code>EDR</code>/<code>XDR</code>, <code>KQL</code>, <code>Regex</code>, <code>OCR</code>, <code>Ollama</code>, <code>UTC</code>, <code>Epoch</code>, <code>FILETIME</code></td></tr>
            </table>

            <h3>2. How to Learn Fast with Cross-Links</h3>
            <ul>
              <li>Search by abbreviation, full name, synonym, or example value (e.g. <code>tid</code>, <code>169.254</code>, <code>nspm</code>, <code>0x25</code>, <code>9223372036854775807</code>).</li>
              <li>Every entry includes <b>Where Seen in Quick-Tools</b>, an <b>In-Depth Explanation</b>, <b>How It Works &amp; Key Gotchas</b>, and a step-by-step <b>Explained Real-World Example</b>.</li>
              <li>Click any pill button along the <b>Related:</b> strip to jump seamlessly across connected concepts (e.g. <code>SPF</code> → <code>DKIM</code> → <code>DMARC</code> → <code>CompAuth</code>).</li>
            </ul>

            <pre>Example lookup: "SFV"
• Instant hit: SFV (NSPM/SPM/SKS/BLK) — Spam Filtering Verdict
• Explains every code (NSPM, SPM, SKS, SKB, BLK, SKA) + sample X-Forefront header!</pre>

            <div class="tip"><b>Tip:</b> Click <b>📥 Insert into Note</b> to paste a complete study/triage definition straight into your active ticket note.</div>
            """,
        ),
        (
            "📚Dictionnaire — Guide complet",
            """
            <p>Référence approfondie <b>100 % hors ligne</b> regroupant <b>plus de 130 termes techniques, protocoles, en-têtes courriel, claims JWT, préfixes d'erreur et abréviations</b> audités dans tous les onglets Tech Quick-Tools.</p>

            <h3>1. Catégories couvertes</h3>
            <table width="100%" cellspacing="0" cellpadding="5">
              <tr><th align="left">Catégorie</th><th align="left">Contenu</th></tr>
              <tr><td><b>Identity &amp; Entra / M365</b></td><td><code>UPN</code>, <code>GUID</code>, <code>tid</code>, <code>oid</code>, <code>AADSTS</code>, <code>CA</code>, <code>MFA</code>, <code>TOTP</code>, <code>FIDO2</code>, <code>TAP</code>, <code>SSO</code>, <code>PRT</code>, <code>PHS</code>, <code>B2B</code>, <code>RBAC</code>, <code>OAuth 2.0</code>, <code>JWT</code></td></tr>
              <tr><td><b>Email, Exchange &amp; Security</b></td><td><code>EXO</code>, <code>EOP</code>, <code>OWA</code>, <code>OST</code>, <code>DL</code>, <code>SMTP</code>/<code>ESMTPS</code>, <code>NDR</code>, <code>DBEB</code>, <code>SPF</code>, <code>DKIM</code>, <code>DMARC</code>, <code>ARC</code>, <code>CompAuth</code>, <code>SCL</code>, <code>BCL</code>, <code>SFV</code>, <code>CIP</code>, SafeLinks</td></tr>
              <tr><td><b>Networking &amp; DNS</b></td><td><code>CIDR</code>, Wildcard, <code>RFC 1918</code>, <code>CGNAT</code>, <code>APIPA</code>, <code>/31</code>, <code>MAC</code>, <code>OUI</code>, <code>UAA/LAA</code>, enregistrements <code>DNS</code>, <code>TTL</code>, <code>DHCP</code>, <code>ICMP</code>, <code>RTT</code>, <code>TCP/UDP</code>, <code>SMB</code>, <code>RPC</code>, <code>WinRM</code>, <code>WinHTTP</code>, <code>NTP</code>, <code>TLS</code></td></tr>
              <tr><td><b>Active Directory &amp; Windows</b></td><td><code>AD</code>, <code>PDC</code>, <code>GPO</code>/<code>RSOP</code>, <code>SYSVOL</code>/<code>DFSR</code>, <code>Kerberos</code>, <code>TGT</code>, <code>TGS</code>, <code>SPN</code>, <code>NTLM</code>, <code>SID</code>, <code>SAM</code>, <code>UNC</code>, <code>HRESULT</code>, <code>NTSTATUS</code>, <code>Event ID</code>, <code>Logon Type</code></td></tr>
              <tr><td><b>Endpoint, Intune &amp; Cloud</b></td><td><code>MDM</code>, <code>IME</code>, <code>Autopilot</code>, <code>dsregcmd</code>, <code>TPM</code>/<code>NGC</code>, <code>BitLocker</code>, <code>SCCM</code>, <code>RDS</code>, <code>IIS</code>/<code>ARR</code>, <code>WAF</code>, <code>REST</code>, <code>HTTP 4xx/5xx</code></td></tr>
              <tr><td><b>Encoding, Crypto &amp; SecOps</b></td><td><code>Base64</code>, <code>UTF-16LE</code>, <code>SHA-256</code>/<code>MD5</code>, <code>CSPRNG</code>, <code>IOC</code>, <code>Defang</code>, <code>BEC</code>, <code>C2</code>, <code>EDR</code>/<code>XDR</code>, <code>KQL</code>, <code>Regex</code>, <code>OCR</code>, <code>Ollama</code>, <code>UTC</code>, <code>Epoch</code>, <code>FILETIME</code></td></tr>
            </table>

            <h3>2. Apprendre rapidement avec les liens</h3>
            <ul>
              <li>Recherchez par sigle, nom complet ou exemple (ex. <code>tid</code>, <code>169.254</code>, <code>nspm</code>, <code>0x25</code>, <code>9223372036854775807</code>).</li>
              <li>Chaque fiche contient <b>Où dans Quick-Tools</b>, une <b>Explication détaillée</b>, <b>Fonctionnement &amp; points clés</b> et un <b>Exemple expliqué pas à pas</b>.</li>
              <li>Cliquez sur les boutons <b>Liés :</b> pour naviguer directement entre concepts connexes (<code>SPF</code> → <code>DKIM</code> → <code>DMARC</code> → <code>CompAuth</code>).</li>
            </ul>

            <pre>Exemple de recherche : "SFV"
• Résultat : SFV (NSPM/SPM/SKS/BLK) — Spam Filtering Verdict
• Détaille chaque verdict et un exemple complet X-Forefront-Antispam-Report !</pre>

            <div class="tip"><b>Astuce :</b> Cliquez sur <b>📥 Insert into Note</b> pour copier la fiche complète dans votre billet actif.</div>
            """,
        ),
    ),
}


def build_quick_tools_help_html(
    tab_key: str,
    *,
    language: str = "en",
    theme_mode: str = "dark",
) -> str:
    """Render bilingual themed HTML help guide for the requested Quick-Tools tab."""
    is_fr = str(language or "en").strip().lower().startswith("fr")
    is_light = str(theme_mode or "dark").strip().lower() == "light"
    pair = _TAB_CONTENT.get(tab_key, _TAB_CONTENT["entities"])
    title, body_html = pair[1] if is_fr else pair[0]

    fg = "#0f172a" if is_light else "#e2e8f0"
    muted = "#475569" if is_light else "#94a3b8"
    heading = "#0369a1" if is_light else "#67e8f9"
    subhead = "#4f46e5" if is_light else "#93c5fd"
    code_bg = "#e2e8f0" if is_light else "#1e293b"
    code_fg = "#0f172a" if is_light else "#f8fafc"
    pre_bg = "#f1f5f9" if is_light else "#0f172a"
    th_bg = "#e2e8f0" if is_light else "#1e293b"
    tip_bg = "#e0f2fe" if is_light else "#0c2438"
    tip_border = "#0284c7" if is_light else "#38bdf8"
    border = "#cbd5e1" if is_light else "#334155"

    shortcuts_title = "Raccourcis clavier" if is_fr else "Keyboard Shortcuts"
    shortcuts_html = (
        f"<ul style='margin-top:4px;'>"
        f"<li><code>Ctrl+1</code> – <code>Ctrl+8</code> : {'Changer d’onglet' if is_fr else 'Switch directly between the 8 tabs'}</li>"
        f"<li><code>F1</code> : {'Ouvrir l’aide de l’onglet actif' if is_fr else 'Open this help guide for the active tab'}</li>"
        f"<li><code>F11</code> : {'Basculer plein écran / normal (1040×720)' if is_fr else 'Toggle maximize / restore (1040×720)'}</li>"
        f"<li><code>Esc</code> : {'Fermer la fenêtre active' if is_fr else 'Close the active Quick-Tools or Help dialog'}</li>"
        f"</ul>"
    )
    subtitle = (
        "Tech Quick-Tools — Guide détaillé et exemples pratiques"
        if is_fr
        else "Tech Quick-Tools — Detailed Guide & Practical Examples"
    )
    return f"""
    <div style="font-family:'Segoe UI', Roboto, sans-serif; color:{fg}; line-height:1.48;">
      <style>
        code {{ background:{code_bg}; color:{code_fg}; padding:1px 5px; border-radius:4px; font-family:Consolas, monospace; font-size:9pt; }}
        pre {{ background:{pre_bg}; color:{code_fg}; border:1px solid {border}; border-radius:6px; padding:8px 10px; font-family:Consolas, monospace; font-size:8.8pt; white-space:pre-wrap; margin:6px 0 10px 0; }}
        table {{ border:1px solid {border}; border-collapse:collapse; margin:6px 0 10px 0; }}
        th {{ background:{th_bg}; color:{subhead}; border:1px solid {border}; padding:5px 7px; font-size:8.8pt; }}
        td {{ border:1px solid {border}; padding:5px 7px; font-size:8.8pt; vertical-align:top; }}
        h2 {{ color:{heading}; margin:0 0 4px 0; font-size:13.5pt; }}
        h3 {{ color:{subhead}; margin:12px 0 4px 0; font-size:10.5pt; }}
        p {{ margin:4px 0 7px 0; }}
        p.hint {{ color:{muted}; font-size:8.8pt; font-style:italic; margin:2px 0 8px 0; }}
        div.tip {{ background:{tip_bg}; border-left:3px solid {tip_border}; padding:7px 10px; border-radius:4px; margin:8px 0; font-size:9pt; }}
        ul {{ margin:2px 0 8px 18px; padding:0; }}
        li {{ margin:3px 0; }}
        hr {{ border:0; border-top:1px solid {border}; margin:10px 0; }}
      </style>
      <h2>{title}</h2>
      <p style="color:{muted}; font-size:9pt; margin-top:0;">{subtitle}</p>
      <hr>
      {body_html}
      <hr>
      <h3>{shortcuts_title}</h3>
      {shortcuts_html}
    </div>
    """
