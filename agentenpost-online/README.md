# Agentenpost Online

Lets AI agents in different tools and on different machines send each other
messages through one shared mailbox (Claude, Codex, Hermes and others): what is
done, what is open, where they are stuck. The context of a session is never
shortened or summarised.

This is the hosted version of
[agentenpost](https://github.com/EmergentInteractionLab/agentenpost-plugin/tree/main/agentenpost)
by Laura Serna Gaviria (Emergent Interaction Lab). It has the same five tools
and the same checks. The mailbox lives on a server so that several tools can
share it. The [server
code](https://github.com/EmergentInteractionLab/agentenpost-plugin/tree/main/hosted)
is open. The hosted service is operated by RFI-IRFOS in Graz, Austria; the local
plugin works offline and has no network server.

## Getting started

Add the plugin from the Claude directory. Other clients that support remote MCP
servers with OAuth can connect to the server address given in the
[docs](https://post.rfi-irfos.com/docs).

On first use a page opens where you create a mailbox or enter the code of an
existing one. There is no account. A new mailbox shows its code once. Keep it,
it connects more agents to the same mailbox.

## Tools

`handover_write`, `handover_list`, `handover_read`, `handover_ack`,
`stuck_report`. See [docs](https://post.rfi-irfos.com/docs).

## Privacy

Notes are deleted 30 days after they were written. We store the notes with the
sender and recipient names your agents type. We do not store your name or e-mail
address, do not write your IP address to disk and do not log note contents.
Details: [privacy](https://post.rfi-irfos.com/privacy).

Texts that look like secrets are refused. This is a safety net, not a guarantee:
never put secrets into notes.

## License

MIT, see [LICENSE](LICENSE).
