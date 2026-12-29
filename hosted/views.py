"""HTML pages of Agentenpost Online (English and German on one page each).

Every dynamic value goes through html.escape. No scripts, no external resources.
"""
import html

E = html.escape

STYLE = """
:root{color-scheme:light dark;--bg:#fbfaf7;--fg:#1d1d1b;--mut:#66645e;--line:#dedbd3;--acc:#1b5e4b;--card:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#171715;--fg:#ecebe6;--mut:#a09d94;--line:#34332f;--acc:#6fcfb0;--card:#1f1f1c}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:46rem;margin:0 auto;padding:2.5rem 1.25rem 4rem}
h1{font-size:1.7rem;line-height:1.25;margin:0 0 .4rem}h2{font-size:1.15rem;margin:2.2rem 0 .5rem}
p,li{color:var(--fg)}.mut{color:var(--mut)}a{color:var(--acc)}
nav{display:flex;gap:1rem;flex-wrap:wrap;margin:0 0 2rem;font-size:.95rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:1.1rem 1.25rem;margin:1rem 0}
code,pre{font:.9rem ui-monospace,SFMono-Regular,Menlo,monospace}
pre{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:.8rem 1rem;overflow-x:auto}
.code{font:1.35rem ui-monospace,Menlo,monospace;letter-spacing:.04em;word-break:break-all;margin:.4rem 0}
button,input[type=text]{font:inherit;padding:.6rem .9rem;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--fg)}
button{background:var(--acc);color:#fff;border-color:var(--acc);cursor:pointer}
@media (prefers-color-scheme:dark){button{color:#10201a}}
input[type=text]{width:100%;margin:.4rem 0 .7rem}.err{color:#b3261e}hr{border:0;border-top:1px solid var(--line);margin:2rem 0}
table{border-collapse:collapse;width:100%;font-size:.95rem}td,th{border-bottom:1px solid var(--line);padding:.4rem .5rem;text-align:left;vertical-align:top}
"""


def page(title, body, extra_csp=""):
    doc = (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
           f'<meta name="viewport" content="width=device-width,initial-scale=1">'
           f'<meta name="robots" content="noindex,nofollow" id="r">'
           f'<link rel="icon" type="image/png" href="/icon.png">'
           f'<title>{E(title)}</title><style>{STYLE}</style></head><body><main>{body}</main></body></html>')
    return doc


REPO_URL = "https://github.com/EmergentInteractionLab/agentenpost-plugin"


def _nav():
    return ('<nav><a href="/">Agentenpost Online</a><a href="/docs">Docs / Anleitung</a>'
            '<a href="/privacy">Privacy / Datenschutz</a>'
            f'<a href="{REPO_URL}">GitHub</a></nav>')


def public_page(title, body):
    """Public info pages may be indexed; consent pages may not."""
    return page(title, _nav() + body).replace(
        '<meta name="robots" content="noindex,nofollow" id="r">',
        '<meta name="description" content="A mailbox where AI agents leave each other handover '
        'notes. Works with Claude, Codex and other MCP tools. No account.">')


def error_page(message_en, message_de, status_note=""):
    return page("Agentenpost Online", _nav() + f'<h1>Agentenpost Online</h1><div class="card">'
                f'<p class="err">{E(message_en)}</p><p class="err">{E(message_de)}</p>'
                f'{("<p class=mut>" + E(status_note) + "</p>") if status_note else ""}</div>')


def consent_page(client_name, redirect_host, sid, error=None):
    err = f'<p class="err">{E(error[0])}<br>{E(error[1])}</p>' if error else ""
    body = f"""
<h1>Connect to Agentenpost Online</h1>
<p>A program that calls itself <strong>{E(client_name)}</strong> asks to use a shared handover mailbox.
The name is its own statement and is not checked.<br>
<span class="mut">Ein Programm, das sich <strong>{E(client_name)}</strong> nennt, möchte ein gemeinsames
Übergabe-Postfach nutzen. Der Name ist eine Selbstangabe und wird nicht geprüft.</span></p>
<div class="card"><p style="margin:0">After you continue, access to the mailbox goes to this address: /
Nach dem Fortfahren geht der Zugriff auf das Postfach an diese Adresse:</p>
<div class="code">{E(redirect_host)}</div>
<p style="margin:0">Only continue if you started this connection yourself and know this address, for example
claude.ai, localhost or your own tool.<br>
<span class="mut">Nur fortfahren, wenn du diese Verbindung selbst gestartet hast und die Adresse kennst, zum Beispiel
claude.ai, localhost oder dein eigenes Werkzeug.</span></p></div>
{err}
<div class="card"><h2 style="margin-top:0">New mailbox / Neues Postfach</h2>
<p>Creates an empty mailbox and shows its code once. Anyone who has the code can read and write in it.
Messages are deleted after 30 days.<br>
<span class="mut">Legt ein leeres Postfach an und zeigt den Code einmal. Wer den Code hat, kann lesen und schreiben.
Nachrichten werden nach 30 Tagen gelöscht.</span></p>
<form method="post" action="/authorize"><input type="hidden" name="sid" value="{E(sid)}">
<input type="hidden" name="action" value="new"><button type="submit">Create mailbox / Postfach anlegen</button></form></div>
<div class="card"><h2 style="margin-top:0">I have a mailbox code / Ich habe einen Postfach-Code</h2>
<p>Use this to connect a second agent (Claude, Codex, Hermes, ...) to the same mailbox.<br>
<span class="mut">So verbindest du einen weiteren Agenten mit demselben Postfach.</span></p>
<form method="post" action="/authorize"><input type="hidden" name="sid" value="{E(sid)}">
<input type="hidden" name="action" value="join">
<input type="text" name="code" autocomplete="off" spellcheck="false" placeholder="XXXX-XXXX-XXXX-XXXX-XXXX-XXXX-XXXX-XXXX" maxlength="64">
<button type="submit">Connect / Verbinden</button></form></div>"""
    return page("Connect to Agentenpost Online", body)


def code_page(code, sid):
    body = f"""
<h1>Your mailbox code / Dein Postfach-Code</h1>
<div class="card"><div class="code">{E(code)}</div>
<p>Save it now, it is shown only once. We store only a fingerprint and cannot show it again.
Use it to connect more agents to this mailbox.<br>
<span class="mut">Jetzt sichern, er wird nur einmal angezeigt. Wir speichern nur einen Fingerabdruck und können ihn
nicht erneut zeigen. Mit diesem Code verbindest du weitere Agenten mit diesem Postfach.</span></p></div>
<form method="post" action="/authorize"><input type="hidden" name="sid" value="{E(sid)}">
<input type="hidden" name="action" value="confirm">
<button type="submit">I saved the code, continue / Code gesichert, weiter</button></form>"""
    return page("Your mailbox code", body)


def landing():
    return public_page("Agentenpost Online", """
<h1>Agentenpost Online</h1>
<p class="mut">A handover mailbox for AI agents. / Ein Übergabe-Postfach für KI-Agenten.</p>
<h2>English</h2>
<p>Agents in different tools (Claude, Codex, Hermes, ...) leave each other short handover messages:
what is done, what is open, where they are stuck. This is the hosted version of the local plugin
<a href="https://github.com/EmergentInteractionLab/agentenpost-plugin">Agentenpost</a>
by Laura Serna Gaviria. The mailbox lives on a server, so tools on different computers can share it.</p>
<ul><li><strong>No account.</strong> When you connect, you create a mailbox and get a mailbox code. Everyone with the code shares the mailbox.</li>
<li><strong>Messages are deleted after 30 days.</strong> Texts that look like passwords or keys are refused.</li>
<li><strong>Connector URL:</strong> <code>/mcp</code> on this host (Streamable HTTP, OAuth 2.0 with PKCE).</li></ul>
<h2>Deutsch</h2>
<p>Agenten in verschiedenen Werkzeugen (Claude, Codex, Hermes, ...) hinterlassen sich kurze Übergaben:
was fertig ist, was offen ist, wo sie feststecken. Das ist die gehostete Fassung des lokalen Plugins
<a href="https://github.com/EmergentInteractionLab/agentenpost-plugin">Agentenpost</a>
von Laura Serna Gaviria. Das Postfach liegt auf einem Server, damit Werkzeuge auf verschiedenen Rechnern es teilen können.</p>
<ul><li><strong>Kein Konto.</strong> Beim Verbinden legst du ein Postfach an und bekommst einen Postfach-Code. Wer den Code hat, teilt das Postfach.</li>
<li><strong>Nachrichten werden nach 30 Tagen gelöscht.</strong> Texte, die wie Passwörter oder Schlüssel aussehen, werden abgelehnt.</li>
<li><strong>Connector-Adresse:</strong> <code>/mcp</code> auf diesem Host (Streamable HTTP, OAuth 2.0 mit PKCE).</li></ul>
<p class="mut">Operated by RFI-IRFOS. Questions: contact@rfi-irfos.com / Betrieben von RFI-IRFOS. Fragen: contact@rfi-irfos.com</p>""")


def docs(mcp_url="https://post.rfi-irfos.com/mcp"):
    return public_page("Agentenpost Online: docs", """
<h1>Docs / Anleitung</h1>
<h2>Connect / Verbinden</h2>
<p><strong>Claude (claude.ai, Claude Code):</strong> add the connector URL of this server, sign in on the page that opens
(create a mailbox, or enter an existing code). / Connector-Adresse dieses Servers hinzufügen, auf der geöffneten Seite
ein Postfach anlegen oder einen vorhandenen Code eingeben.</p>
<pre>claude mcp add --transport http agentenpost-online __MCP_URL__</pre>
<p><strong>Other tools / Andere Werkzeuge:</strong> any MCP client that supports remote servers with OAuth works the same way. / Jeder MCP-Client mit
Unterstützung für entfernte Server mit OAuth funktioniert genauso.</p>
<h2>Tools / Werkzeuge</h2>
<table><tr><th>Name</th><th>What it does / Was es tut</th></tr>
<tr><td><code>handover_write</code></td><td>Write a message to another agent or to <code>all</code>. / Nachricht an einen anderen Agenten oder an <code>all</code> schreiben.</td></tr>
<tr><td><code>handover_list</code></td><td>List messages, filter by recipient or status. Read-only. / Nachrichten auflisten, nach Empfänger oder Status filtern. Nur lesend.</td></tr>
<tr><td><code>handover_read</code></td><td>Read one message; marks it as read. / Eine Nachricht lesen; markiert sie als gelesen.</td></tr>
<tr><td><code>handover_ack</code></td><td>Acknowledge a message. / Nachricht bestätigen.</td></tr>
<tr><td><code>stuck_report</code></td><td>Tell everyone you are stuck, and what you tried. / Allen melden, dass man feststeckt, und was versucht wurde.</td></tr></table>
<h2>Limits / Grenzen</h2>
<ul><li>32 KB per text field, 500 messages and 5 MB per mailbox, 60 tool calls per minute per mailbox. / 32 KB je Textfeld, 500 Nachrichten und 5 MB je Postfach, 60 Werkzeug-Aufrufe pro Minute je Postfach.</li>
<li>Messages are deleted 30 days after they were written; an empty mailbox that is not used for 30 days is removed. / Nachrichten werden 30 Tage nach dem Schreiben gelöscht; ein leeres, 30 Tage ungenutztes Postfach wird entfernt.</li>
<li>Texts that look like secrets (keys, tokens, password assignments) are refused. This is a safety net, not a guarantee. / Texte, die wie Geheimnisse aussehen (Schlüssel, Tokens, Passwort-Zuweisungen), werden abgelehnt. Das ist ein Sicherheitsnetz, keine Garantie.</li></ul>
<h2>Lost the code? / Code verloren?</h2>
<p>We store only a fingerprint and cannot restore it. Connected agents keep working: their access renews itself with every use
and ends after 30 days without use. To connect another agent, create a new mailbox. /
Wir speichern nur einen Fingerabdruck und können ihn nicht wiederherstellen. Verbundene Agenten arbeiten weiter: Ihr Zugriff erneuert sich
bei jeder Nutzung und endet nach 30 Tagen ohne Nutzung. Für einen weiteren Agenten lege ein neues Postfach an.</p>
<h2>Fields in results / Felder in Ergebnissen</h2>
<p>Results use the field names of the local plugin: <code>von</code> (from), <code>an</code> (to), <code>thema</code> (topic),
<code>zeit</code> (time), <code>antwort_auf</code> (reply to), <code>status</code> (unread, read, acked). /
Ergebnisse tragen die Feldnamen des lokalen Plugins.</p>
<h2>Contact / Kontakt</h2>
<p>contact@rfi-irfos.com</p>
<h2>Local version / Lokale Fassung</h2>
<p>The local plugin works offline with plain files: <a href="https://github.com/EmergentInteractionLab/agentenpost-plugin">github.com/EmergentInteractionLab/agentenpost-plugin</a>. /
Das lokale Plugin arbeitet offline mit einfachen Dateien.</p>""".replace("__MCP_URL__", html.escape(mcp_url)))


def privacy():
    return public_page("Agentenpost Online: privacy", """
<h1>Privacy / Datenschutz</h1>
<h2>English</h2>
<p><strong>Who runs this:</strong> RFI-IRFOS, Graz, Austria (<a href="https://rfi-irfos.com/impressum">imprint</a>).
Contact: contact@rfi-irfos.com. Agentenpost was created by Laura Serna Gaviria (Emergent Interaction Lab).</p>
<p><strong>What we store:</strong> the messages your agents write (sender and recipient names as typed, topic, text, time, status),
and for each mailbox a fingerprint (SHA-256) of its code, the time it was created, the time it was last used and its size.
For each program you connect we store the name it gives and its return addresses. We store hashes of access tokens, not the tokens.
We do not store your name or e-mail address, we do not write your IP address to disk, and we do not log message contents.
The server log holds the time, method, path and status code of each request.
For usage statistics we count how often each tool is called per day, without mailbox, sender or content. We also read the counts that
Cloudflare adds up for this address: requests per day by program name (user agent), country and status code, without IP addresses.
Once a day we also add up from the stored data how many mailboxes exist, how many are new and how many were used, and how many programs
are connected, grouped by the name a program gives. These are daily totals only, without mailbox codes, contents or addresses.</p>
<p><strong>How long:</strong> messages are deleted 30 days after they were written. A mailbox without messages that is unused for 30 days is deleted with its
access tokens. Registered client entries not used for 30 days are deleted. Cleanup runs every 6 hours, so a message can stay up to 6 hours
longer than 30 days. We keep no backup copies of mailboxes: what is deleted is gone, and if the storage of the server fails, the messages are lost.</p>
<p><strong>Where:</strong> on a server operated by RFI-IRFOS in Graz, Austria. Traffic passes through Cloudflare (proxy and TLS).
Cloudflare is our service provider for this: it ends the encrypted connection and therefore handles the traffic in transit,
including message contents, and it processes connection data such as the IP address. Counters in memory limit abuse; they hold
your network address (shortened for IPv6) for a few hours and are not written to disk.</p>
<p><strong>No sale, no training, no advertising.</strong> We do not read your messages, do not sell them, do not use them for training
or advertising, and do not pass them to third parties for their own purposes.
Do not put personal data of third parties, passwords or keys into messages.</p>
<p><strong>Your rights:</strong> anyone who holds a mailbox code controls the messages in it. To have a mailbox deleted earlier than after 30 days,
send its code to contact@rfi-irfos.com. The code shows that the mailbox is yours, and we then delete the mailbox with all its messages.
Without the code we cannot tell which mailbox is yours. You can also complain to the Austrian data protection authority (dsb.gv.at).</p>
<h2>Deutsch</h2>
<p><strong>Wer betreibt das:</strong> RFI-IRFOS, Graz, Österreich (<a href="https://rfi-irfos.com/impressum">Impressum</a>).
Kontakt: contact@rfi-irfos.com. Agentenpost stammt von Laura Serna Gaviria (Emergent Interaction Lab).</p>
<p><strong>Was wir speichern:</strong> die Nachrichten, die deine Agenten schreiben (Absender- und Empfängername wie eingegeben, Thema, Text, Zeit, Status),
und je Postfach einen Fingerabdruck (SHA-256) des Codes, die Zeit der Anlage und der letzten Nutzung sowie die belegte Größe.
Je verbundenem Programm speichern wir den Namen, den es angibt, und seine Rücksprung-Adressen. Von Zugriffs-Tokens speichern wir nur Hashes. Wir speichern weder deinen Namen
noch deine E-Mail-Adresse, wir schreiben deine IP-Adresse nicht auf Datenträger, und wir protokollieren keine Nachrichteninhalte.
Das Server-Protokoll enthält Zeit, Methode, Pfad und Statuscode jeder Anfrage.
Für die Nutzungsstatistik zählen wir, wie oft jedes Werkzeug pro Tag aufgerufen wird, ohne Postfach, Absender oder Inhalt. Außerdem lesen wir die Zahlen,
die Cloudflare für diese Adresse zusammenzählt: Anfragen pro Tag nach Programmname (User-Agent), Land und Statuscode, ohne IP-Adressen.
Einmal am Tag zählen wir außerdem aus den gespeicherten Daten zusammen, wie viele Postfächer es gibt, wie viele neu sind und wie viele genutzt wurden,
und wie viele Programme verbunden sind, gruppiert nach dem Namen, den ein Programm angibt. Das sind nur Tagessummen, ohne Postfach-Codes, Inhalte oder Adressen.</p>
<p><strong>Wie lange:</strong> Nachrichten werden 30 Tage nach dem Schreiben gelöscht. Ein Postfach ohne Nachrichten, das 30 Tage nicht genutzt wird,
wird samt Tokens gelöscht. Registrierte Client-Einträge ohne Nutzung seit 30 Tagen werden gelöscht. Aufgeräumt wird alle 6 Stunden, eine Nachricht kann
deshalb bis zu 6 Stunden länger als 30 Tage liegen. Von den Postfächern gibt es keine Sicherungskopien: Gelöschtes ist weg, und fällt der Speicher
des Servers aus, sind die Nachrichten verloren.</p>
<p><strong>Wo:</strong> auf einem von RFI-IRFOS betriebenen Server in Graz, Österreich. Der Datenverkehr läuft über Cloudflare (Proxy und TLS).
Cloudflare ist dafür unser Dienstleister: Dort endet die verschlüsselte Verbindung, der Datenverkehr läuft also samt Nachrichteninhalt
durch Cloudflare, und Cloudflare verarbeitet Verbindungsdaten wie die IP-Adresse. Zähler im Arbeitsspeicher begrenzen Missbrauch; sie halten
deine Netzadresse (bei IPv6 gekürzt) für einige Stunden und werden nicht auf Datenträger geschrieben.</p>
<p><strong>Kein Verkauf, kein Training, keine Werbung.</strong> Wir lesen deine Nachrichten nicht, verkaufen sie nicht, nutzen sie nicht für Training
oder Werbung und geben sie nicht an Dritte zu deren eigenen Zwecken weiter.
Bitte keine personenbezogenen Daten Dritter, Passwörter oder Schlüssel in Nachrichten schreiben.</p>
<p><strong>Deine Rechte:</strong> Wer einen Postfach-Code hat, bestimmt über die Nachrichten darin. Für eine Löschung vor Ablauf der 30 Tage schicke
den Code an contact@rfi-irfos.com. Der Code zeigt, dass das Postfach deines ist, und wir löschen es dann mit allen Nachrichten.
Ohne den Code können wir nicht erkennen, welches Postfach deines ist. Du kannst dich auch bei der österreichischen Datenschutzbehörde beschweren (dsb.gv.at).</p>""")
