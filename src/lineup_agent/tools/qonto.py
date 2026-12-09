"""Qonto business accounts, through Qonto's own MCP server (docs/qonto.md).

A connector of ``MCP_SERVERS`` whose address is Qonto's gets these tools instead of the
generic three of tools/connectors.py, each named after the connector (``bank`` gives
``bank_read``, ``bank_attach_file``...), so several organisations each have their own:

- ``<name>_help`` and ``<name>_read``: a curated list of read tools only (``READ_TOOLS``),
  described in our own words, never the server's. Reads taint the request: a payment's
  label or a client's name is others' text. A transactions search without an account
  goes through every account, each under its name (Qonto refuses one without).
- ``<name>_invoice_pdf``: a finalized client invoice's PDF, kept for the user.
- With ``"writes": "confirm"``, paperwork, never money: attach a receipt to a payment,
  draft and change a client invoice, finalize it, mark it paid. Every one waits for the
  user's go, shown whole by the code; finalizing (a numbered invoice can't change after)
  only from a message the user wrote, never by a scheduled task alone. A PDF the agent
  wrote with create_pdf is never attached as a receipt.

Nothing here can move money: Qonto's MCP server has no tool that pays, and what it can do
is bounded by the scopes granted at sign-in.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from lineup_agent.autonomy import counterparty_key, register_attach_file
from lineup_agent.conversations import Attachment
from lineup_agent.i18n import Strings, strings
from lineup_agent.tools.base import PINNED_DIGEST, Tool, ToolContext, ToolError
from lineup_agent.tools.connectors import Connector
from lineup_agent.tools.documents import marked_here

RECEIPT_TYPES = frozenset({"application/pdf", "image/jpeg", "image/png"})
MAX_RECEIPT_BYTES = 15 * 1024 * 1024
PDF_WAITS = (2, 3, 5, 10)  # seconds, while Qonto renders a finalized invoice
MAX_RESULT_CHARS = 12_000
MAX_SCHEMA_CHARS = 4_000
TRANSFER_TIMEOUT = 120
# Our own descriptions: the server's text would sit in every request, read or not.
READ_TOOLS = {
    "get_organization": "The organization and its bank accounts with balances.",
    "list_bank_accounts": "Bank accounts with their balances.",
    "list_transactions": (
        "Transactions of a bank account (bank_account_id from list_bank_accounts); filter by "
        "dates (ISO 8601) and status. Without an account, every account is searched, each "
        "under its name."
    ),
    "get_transaction": "One transaction in detail.",
    "list_client_invoices": "Invoices sent to clients, with status and amounts.",
    "get_client_invoice": "One client invoice in detail, with each line's VAT exemption code.",
    "list_supplier_invoices": "Invoices received from suppliers, with status and amounts.",
    "get_supplier_invoice": "One supplier invoice in detail.",
    "list_quotes": "Quotes sent to clients.",
    "get_quote": "One quote in detail.",
    "list_credit_notes": "Credit notes issued to clients.",
    "get_credit_note": "One credit note in detail.",
    "list_clients": "Clients of the business.",
    "get_client": "One client in detail.",
    "list_labels": "Labels used on transactions.",
    "list_transaction_attachments": "Files attached to one transaction (receipts).",
    "list_cash_flow_categories": "Cash-flow categories used on transactions.",
}
# What the paperwork needs of the server, and the scopes that grant it (docs/qonto.md).
WRITE_SCOPES = "attachment.read attachment.write client_invoice.write"
_SCHEMA_KEYS = {"type", "required", "items", "enum", "format", "minimum", "maximum", "default"}


def clean_schema(node: Any, depth: int = 0) -> Any:
    """The server's input schema without its free text: names, types and enums only."""
    if not isinstance(node, dict) or depth > 6:
        return {}
    out = {key: node[key] for key in _SCHEMA_KEYS if key in node and key != "items"}
    if isinstance(out.get("enum"), list):
        out["enum"] = [v for v in out["enum"] if not isinstance(v, str) or len(v) <= 64]
    if "items" in node:
        out["items"] = clean_schema(node["items"], depth + 1)
    if isinstance(node.get("properties"), dict):
        out["properties"] = {
            str(name)[:64]: clean_schema(sub, depth + 1) for name, sub in node["properties"].items()
        }
    return out


def required_choice(schema: Any) -> str:
    """What the schema's alternatives require ("Needs bank_account_id or iban."), which the
    cleaned schema can't say: they are dropped with the server's other constructs."""
    if not isinstance(schema, dict) or not isinstance(schema.get("properties"), dict):
        return ""
    names = {n for n in schema["properties"] if isinstance(n, str) and len(n) <= 64}
    for key in ("anyOf", "oneOf"):
        choices = [
            " and ".join(str(n) for n in alt["required"] if n in names)
            for alt in schema.get(key) or []
            if isinstance(alt, dict) and isinstance(alt.get("required"), list)
        ]
        if choices := [c for c in choices if c]:
            return f" Needs {' or '.join(choices)}."
    return ""


def _find(data: Any, key: str) -> Any:
    """The first value under this key, at any depth of a Qonto answer."""
    if isinstance(data, dict):
        if key in data:
            return data[key]
        values: list[Any] = list(data.values())
    elif isinstance(data, list):
        values = data
    else:
        return None
    for value in values:
        if (found := _find(value, key)) is not None:
            return found
    return None


def _amount(value: Any) -> str:
    if isinstance(value, dict):
        return f"{value.get('value')} {value.get('currency') or ''}".strip()
    return str(value)


def _id(args: dict[str, Any], key: str) -> str:
    value = str(args.get(key) or "").strip()
    if not value:
        raise ToolError(f"{key} is required.")
    return value


def _day(value: Any, s: Strings) -> str:
    """An ISO date as people read it; anything else as it is."""
    try:
        day = date.fromisoformat(str(value)[:10])
    except ValueError:
        return str(value)
    return s.when_date_year.format(
        weekday=s.when_weekdays[day.weekday()],
        day=s.when_first if day.day == 1 else day.day,
        month=s.when_months[day.month - 1],
        year=day.year,
    )


VOLATILE_KEYS = frozenset({"updated_at", "expires_at", "url"})


def _stable(data: Any) -> Any:
    """A Qonto record without what changes by itself: signed links (``url``, ``*_url``)
    and the last update's time."""
    if isinstance(data, dict):
        return {
            k: _stable(v)
            for k, v in data.items()
            if k not in VOLATILE_KEYS and not str(k).endswith("_url")
        }
    if isinstance(data, list):
        return [_stable(v) for v in data]
    return data


def _https(url: Any, what: str) -> str:
    """A file link Qonto handed out: https only, never an address of the user's own."""
    text = str(url or "")
    if urlsplit(text).scheme != "https" or not urlsplit(text).hostname:
        raise ToolError(f"Qonto gave no usable link for the {what}.")
    return text


_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "description": {"type": "string"},
        "quantity": {"type": "string", "description": 'Decimal string, e.g. "20" days.'},
        "unit": {"type": "string", "description": "e.g. day, hour, unit"},
        "unit_price": {"type": "string", "description": 'Excluding VAT, e.g. "550.00".'},
        "vat_rate": {"type": "string", "description": '"0.2" for 20 %.'},
        "vat_exemption_reason": {
            "type": "string",
            "description": (
                "Qonto's VAT exemption code for a 0 % line; the codes depend on the "
                "company's country."
            ),
        },
    },
    "required": ["title", "quantity", "unit_price", "vat_rate"],
}
_INVOICE_FIELDS = {
    "client_id": {"type": "string"},
    "issue_date": {"type": "string", "description": "YYYY-MM-DD"},
    "due_date": {"type": "string", "description": "YYYY-MM-DD"},
    "performance_start_date": {"type": "string"},
    "performance_end_date": {"type": "string"},
    "currency": {"type": "string", "description": "ISO 4217; EUR when left out."},
    "items": {"type": "array", "items": _ITEM_SCHEMA},
    "number": {"type": "string", "description": "Only if the user's numbering needs it."},
    "header": {"type": "string"},
    "footer": {"type": "string"},
    "terms_and_conditions": {"type": "string"},
}
_ITEM_TEXT_FIELDS = ("title", "description", "quantity", "unit", "vat_rate", "vat_exemption_reason")


def _zero_rate(value: Any) -> bool:
    try:
        return float(value) == 0
    except (TypeError, ValueError):
        return False


def keep_exemptions(items: list[dict[str, Any]], current: list[Any]) -> None:
    """Qonto takes a draft's lines as sent: a 0 % line sent without its exemption code
    keeps the one its line had, matched by title, else by position."""
    current = [line for line in current if isinstance(line, dict)]
    by_title = {line.get("title"): line for line in current}
    for index, item in enumerate(items):
        if item.get("vat_exemption_reason") or not _zero_rate(item.get("vat_rate")):
            continue
        line = by_title.get(item.get("title")) or (current[index] if index < len(current) else {})
        if line.get("vat_exemption_reason"):
            item["vat_exemption_reason"] = str(line["vat_exemption_reason"])


def invoice_args(args: dict[str, Any]) -> dict[str, Any]:
    """The draft's fields as Qonto takes them."""
    currency = str(args.get("currency") or "EUR").upper()
    out: dict[str, Any] = {
        k: args[k] for k in _INVOICE_FIELDS if args.get(k) and k not in ("items", "currency")
    }
    if "items" in args:
        out["items"] = [
            {
                **{k: str(item[k]) for k in _ITEM_TEXT_FIELDS if item.get(k) not in (None, "")},
                "unit_price": {"value": str(item.get("unit_price")), "currency": currency},
            }
            for item in args.get("items") or []
            if isinstance(item, dict)
        ]
    return out


class Qonto:
    """One Qonto organisation, reached through its connector."""

    def __init__(self, connector: Connector) -> None:
        self.connector = connector
        self.name, self.label = connector.name, connector.label
        self._client = connector.client
        self._s = strings(connector.language)

    async def call(self, name: str, arguments: dict[str, Any]) -> str:
        try:
            return await self._client.call(name, arguments)
        except ToolError as exc:
            if "oauth scope" in str(exc).lower():
                raise ToolError(
                    f"{self.label}'s sign-in was granted without this action: disconnect it "
                    "and sign in again with the write scopes (docs/qonto.md)."
                ) from exc
            raise

    async def call_json(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        text = await self.call(name, arguments)
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ToolError(f"{self.label} sent an unexpected answer to {name}.") from exc
        return data if isinstance(data, dict) else {"items": data}

    async def upload(self, url: str, data: bytes, mimetype: str) -> None:
        http, target = self._client.http, _https(url, "upload")
        try:
            resp = await http.put(
                target,
                content=data,
                headers={"Content-Type": mimetype},
                timeout=TRANSFER_TIMEOUT,
            )
        except Exception as exc:
            raise ToolError(f"Qonto upload failed: {type(exc).__name__}") from exc
        if resp.is_error:
            raise ToolError(f"Qonto upload failed: HTTP {resp.status_code}")

    async def download(self, url: str) -> bytes:
        http, target = self._client.http, _https(url, "file")
        try:
            resp = await http.get(target, timeout=TRANSFER_TIMEOUT)
            resp.raise_for_status()
        except Exception as exc:
            raise ToolError(f"Qonto download failed: {type(exc).__name__}") from exc
        return resp.content

    async def bank_accounts(self) -> list[dict[str, Any]]:
        """The accounts a transactions search goes through when none is named."""
        accounts = [
            a
            for a in _find(await self.call_json("list_bank_accounts", {}), "bank_accounts") or []
            if isinstance(a, dict) and a.get("id")
        ]
        if not accounts:
            raise ToolError(f"{self.label} lists no bank account.")
        return accounts

    async def transactions(self, args: dict[str, Any]) -> str:
        """One search per account, each headed with its name and id, within one result."""
        if args.get("bank_account_id") or args.get("iban"):
            return (await self.call("list_transactions", args))[:MAX_RESULT_CHARS]
        accounts = await self.bank_accounts()
        if len(accounts) == 1:
            found = await self.call(
                "list_transactions", {**args, "bank_account_id": accounts[0]["id"]}
            )
            return found[:MAX_RESULT_CHARS]
        share = MAX_RESULT_CHARS // len(accounts)
        parts = []
        for account in accounts:
            found = await self.call("list_transactions", {**args, "bank_account_id": account["id"]})
            parts.append(f"{account.get('name') or '?'} ({account['id']}):\n{found[:share]}")
        return "\n\n".join(parts)

    # --- Reads --------------------------------------------------------------------------

    def _checked(self, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        name = str(args.get("tool") or "")
        if name not in READ_TOOLS:
            raise ToolError(
                f"{name!r} is not one of {self.name}_read's tools: see {self.name}_help."
            )
        arguments = args.get("arguments") or {}
        if not isinstance(arguments, dict):
            raise ToolError("arguments are the tool's own arguments, as an object.")
        return name, arguments

    async def help(self, args: dict[str, Any], _: ToolContext) -> str:
        wanted = [str(n) for n in args.get("tools") or []]
        if not wanted:
            return "\n".join(f"{name}: {text}" for name, text in READ_TOOLS.items())
        specs = await self.connector.specs()
        parts = []
        for name in wanted:
            if name not in READ_TOOLS:
                parts.append(f"## {name}\nNot one of the read tools.")
                continue
            spec = specs.get(name)
            if spec is None:
                parts.append(f"## {name}\n{self.label} does not offer it.")
                continue
            schema = json.dumps(clean_schema(spec.get("inputSchema")), ensure_ascii=False)
            if len(schema) > MAX_SCHEMA_CHARS:
                schema = "{}"
            parts.append(
                f"## {name}\n{READ_TOOLS[name]}{required_choice(spec.get('inputSchema'))}\n"
                f"Arguments (JSON schema): {schema}"
            )
        return "\n\n".join(parts)

    async def read(self, args: dict[str, Any], _: ToolContext) -> str:
        name, arguments = self._checked(args)
        if name == "list_transactions":
            return await self.transactions(arguments)
        return (await self.call(name, arguments))[:MAX_RESULT_CHARS]

    # --- What the user approves -----------------------------------------------------------

    async def payment_line(self, transaction_id: str) -> str:
        data = await self.call_json("get_transaction", {"id": transaction_id})
        side = "+" if _find(data, "side") == "credit" else "−"
        moment = _find(data, "settled_at") or _find(data, "emitted_at") or ""
        return self._s.qonto_payment.format(
            counterparty=_find(data, "label"),
            amount=f"{side}{_find(data, 'amount')} {_find(data, 'currency') or ''}".strip(),
            date=_day(moment, self._s),
        )

    def invoice_line(self, data: Any) -> str:
        return self._s.qonto_invoice.format(
            number=_find(data, "number") or self._s.qonto_unnumbered,
            client=_find(_find(data, "client") or {}, "name") or "?",
            total=_amount(_find(data, "total_amount")),
        )

    def item_line(self, item: dict[str, Any], currency: str) -> str:
        s = self._s
        price = item.get("unit_price")
        price = _amount(price) if isinstance(price, dict) else f"{price} {currency}"
        line = s.qonto_item.format(
            title=item.get("title"),
            description=f" ({item['description']})" if item.get("description") else "",
            quantity=item.get("quantity"),
            unit=item.get("unit") or "",
            price=price,
            rate=item.get("vat_rate"),
        ).replace("  ", " ")
        if item.get("vat_exemption_reason"):
            line += s.qonto_exemption.format(code=item["vat_exemption_reason"])
        return line

    async def invoice(self, invoice_id: str) -> dict[str, Any]:
        """What a finalized or paid invoice is approved as: its digest pins it."""
        data = await self.call_json("get_client_invoice", {"id": invoice_id})
        items = [i for i in _find(data, "items") or [] if isinstance(i, dict)]
        view = {
            "line": self.invoice_line(data),
            "status": str(_find(data, "status") or "?"),
            "issued": _day(_find(data, "issue_date") or "?", self._s),
            "due": _day(_find(data, "due_date") or "?", self._s),
            "iban": str(_find(_find(data, "payment_methods") or {}, "iban") or "?"),
            "items": [self.item_line(i, str(_find(data, "currency") or "")) for i in items],
        }
        # The whole record, not only what is shown: the client, the payment details, the
        # header, footer and terms, the dates. Links and timestamps that change by
        # themselves are left out, so only a real change refuses the go.
        record = json.dumps(_stable(data), ensure_ascii=False, sort_keys=True)
        return view | {"digest": hashlib.sha256(record.encode()).hexdigest()[:32]}

    def invoice_text(self, view: dict[str, Any]) -> str:
        return view["line"] + self._s.qonto_invoice_detail.format(
            status=view["status"],
            issued=view["issued"],
            due=view["due"],
            iban=view["iban"],
            items="; ".join(view["items"]),
        )

    async def pin(self, args: dict[str, Any]) -> str:
        return (await self.invoice(_id(args, "invoice_id")))["digest"]

    async def as_approved(self, args: dict[str, Any]) -> dict[str, Any]:
        """The invoice as it is now, refused when it is no longer the one the user saw."""
        view = await self.invoice(_id(args, "invoice_id"))
        pinned = args.get(PINNED_DIGEST)
        if pinned is not None and view["digest"] != pinned:
            raise ToolError(
                "The invoice changed since the user saw it: nothing was done. Show it to them "
                "again and ask."
            )
        return view

    async def check_pinned(self, args: dict[str, Any]) -> None:
        if not args.get(PINNED_DIGEST):
            raise ToolError("This runs only as the user approved it, from the list of waits.")
        await self.as_approved(args)

    @staticmethod
    def own_file(args: dict[str, Any], ctx: ToolContext) -> bool:
        """The file is one the user gave, not one an email, a page or a drive handed over."""
        file = ctx.conversation.files.get(str(args.get("file_name") or ""))
        return file is not None and file.origin == "user"

    async def attach_pattern(self, args: dict[str, Any]) -> dict[str, str]:
        """The supplier as Qonto names the payment's counterparty, read from the transaction
        itself and never from an argument the model wrote."""
        data = await self.call_json("get_transaction", {"id": _id(args, "transaction_id")})
        name = _find(data, "clean_counterparty_name") or _find(data, "label")
        if not isinstance(name, str) or not counterparty_key(name):
            raise ToolError("Qonto gives no counterparty for this payment.")
        return {"counterparty": counterparty_key(name)}

    async def describe_attach(self, args: dict[str, Any]) -> str:
        return self._s.qonto_attach_summary.format(
            label=self.label,
            file=args.get("file_name"),
            payment=await self.payment_line(_id(args, "transaction_id")),
        )

    async def describe_draft(self, args: dict[str, Any]) -> str:
        """Every field, so the user approves exactly what goes in."""
        s = self._s
        client = "?"
        if args.get("client_id"):
            client = _find(await self.call_json("get_client", {"id": args["client_id"]}), "name")
        currency = str(args.get("currency") or "EUR").upper()
        items = [dict(i) for i in args.get("items") or [] if isinstance(i, dict)]
        draft: dict[str, Any] = {}
        if args.get("invoice_id"):
            # The draft as Qonto has it: its number, client and total, and the exemption
            # codes its lines keep (update_draft sends them), shown as they will be.
            draft = await self.call_json("get_client_invoice", {"id": _id(args, "invoice_id")})
            keep_exemptions(items, _find(draft, "items") or [])
            if not args.get("client_id"):
                client = _find(_find(draft, "client") or {}, "name") or "?"
        lines = "; ".join(self.item_line(item, currency) for item in items)
        fields = ", ".join(
            f"{key}={value}"
            for key, value in args.items()
            if key not in {"items", "client_id", "invoice_id", PINNED_DIGEST}
        )
        if draft:
            return s.qonto_draft_change.format(
                label=self.label,
                invoice=self.invoice_line(draft),
                client=client,
                fields=fields,
                items=lines,
            )
        return s.qonto_draft_new.format(label=self.label, client=client, fields=fields, items=lines)

    async def describe_finalize(self, args: dict[str, Any]) -> str:
        line = self.invoice_text(await self.as_approved(args))
        return self._s.qonto_finalize_summary.format(label=self.label, invoice=line)

    async def describe_paid(self, args: dict[str, Any]) -> str:
        line = self.invoice_text(await self.as_approved(args))
        text = self._s.qonto_paid_summary.format(label=self.label, invoice=line)
        if args.get("paid_at"):
            text += self._s.qonto_paid_on.format(date=_day(args["paid_at"], self._s))
        return text

    # --- Paperwork --------------------------------------------------------------------------

    def attachable(self, args: dict[str, Any], ctx: ToolContext) -> Attachment:
        file = ctx.conversation.files.get(str(args.get("file_name") or ""))
        if file is None:
            raise ToolError("No kept file with this name: see list_saved_files.")
        if file.mimetype not in RECEIPT_TYPES or len(file.data) > MAX_RECEIPT_BYTES:
            raise ToolError("Qonto takes PDF, JPEG or PNG files up to 15 MB.")
        # Anything the agent made (a PDF, a drawing, a page copied, a script's output) is no
        # receipt; the PDF's own mark is checked too, should it come back under another origin.
        if file.origin == "agent" or marked_here(file):
            raise ToolError(
                f"{file.filename} was made here (create_pdf or another tool): it is not a "
                "receipt, only the vendor's own invoice is. Attach the file their email or "
                "site gave, or tell the user the payment has none yet and where to get it."
            )
        return file

    def vet_attach(self, args: dict[str, Any], ctx: ToolContext) -> None:
        _id(args, "transaction_id")
        self.attachable(args, ctx)

    async def attach(self, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        transaction_id = _id(args, "transaction_id")
        file = self.attachable(args, ctx)
        upload = await self.call_json(
            "request_attachment_upload",
            {
                "file_name": file.filename,
                "content_type": file.mimetype,
                "size_bytes": len(file.data),
            },
        )
        url, blob = _find(upload, "upload_url"), _find(upload, "blob_ref")
        if not url or not blob:
            raise ToolError("Qonto gave no place to upload the file.")
        await self.upload(str(url), file.data, file.mimetype)
        await self.call_json(
            "upload_attachment",
            {"blob_ref": blob, "target": "transaction", "transaction_id": transaction_id},
        )
        return {"attached": file.filename}

    async def iban(self) -> str:
        accounts = await self.bank_accounts()
        main = next((a for a in accounts if a.get("main")), accounts[0])
        if not main.get("iban"):
            raise ToolError(f"{self.label} has no account with an IBAN to put on the invoice.")
        return str(main["iban"])

    async def create_draft(self, args: dict[str, Any], _: ToolContext) -> dict[str, Any]:
        invoice = invoice_args(args) | {
            "currency": str(args.get("currency") or "EUR").upper(),
            "status": "draft",
            "payment_methods": {"iban": await self.iban()},
        }
        data = await self.call_json("create_client_invoice", invoice)
        return {
            "draft_id": _find(data, "id"),
            "total": _amount(_find(data, "total_amount")),
            "status": _find(data, "status"),
        }

    async def update_draft(self, args: dict[str, Any], _: ToolContext) -> dict[str, Any]:
        invoice_id = _id(args, "invoice_id")
        changes = invoice_args(args)
        if changes.get("items"):
            draft = await self.call_json("get_client_invoice", {"id": invoice_id})
            keep_exemptions(changes["items"], _find(draft, "items") or [])
        data = await self.call_json("update_client_invoice", {"id": invoice_id, **changes})
        return {"total": _amount(_find(data, "total_amount")), "status": _find(data, "status")}

    async def invoice_pdf(self, invoice_id: str) -> Attachment:
        data = await self.call_json("get_client_invoice", {"id": invoice_id})
        attachment_id = _find(data, "attachment_id")
        if not attachment_id:
            raise ToolError("Qonto has no PDF for this invoice yet (still a draft?).")
        meta = await self.call_json("get_attachment", {"id": attachment_id})
        url = _find(meta, "url")
        if not url:
            raise ToolError("Qonto gave no link to the invoice's PDF.")
        name = f"{_find(data, 'number') or invoice_id}.pdf"
        return Attachment(name, "application/pdf", await self.download(str(url)), "qonto")

    async def finalized_pdf(self, invoice_id: str) -> Attachment | None:
        # Qonto renders the PDF a few seconds after the invoice is finalized.
        for wait in PDF_WAITS:
            try:
                return await self.invoice_pdf(invoice_id)
            except ToolError:
                await asyncio.sleep(wait)
        try:
            return await self.invoice_pdf(invoice_id)
        except ToolError:
            return None

    async def get_pdf(self, args: dict[str, Any], ctx: ToolContext) -> Attachment:
        return ctx.conversation.keep_file(await self.invoice_pdf(_id(args, "invoice_id")))

    async def finalize(self, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        invoice_id = _id(args, "invoice_id")
        await self.check_pinned(args)
        await self.call_json("change_client_invoice_status", {"id": invoice_id, "finalize": True})
        pdf = await self.finalized_pdf(invoice_id)
        if pdf is None:
            return {
                "finalized": True,
                "pdf": None,
                "note": (
                    "Finalized, but Qonto had not made its PDF yet. Get it later with "
                    f"{self.name}_invoice_pdf."
                ),
            }
        kept = ctx.conversation.keep_file(pdf)
        ctx.actions.append({"type": "share_file", "name": kept.filename})
        return {
            "finalized": True,
            "pdf": kept.filename,
            "note": "The PDF is shared with the user; save_file_to_drive files it, on their go.",
        }

    async def mark_paid(self, args: dict[str, Any], _: ToolContext) -> dict[str, Any]:
        params = {"id": _id(args, "invoice_id")}
        await self.check_pinned(args)
        if args.get("paid_at"):
            params["paid_at"] = str(args["paid_at"])
        data = await self.call_json("mark_client_invoice_as_paid", params)
        return {"status": _find(data, "status") or "paid"}


def _vet_invoice(args: dict[str, Any], _: ToolContext) -> None:
    _id(args, "invoice_id")


def _vet_draft(args: dict[str, Any], _: ToolContext) -> None:
    items = args.get("items")
    if items is not None and not (
        isinstance(items, list) and all(isinstance(i, dict) for i in items)
    ):
        raise ToolError("items is a list of invoice lines, each an object.")


def _vet_update(args: dict[str, Any], ctx: ToolContext) -> None:
    _vet_invoice(args, ctx)
    _vet_draft(args, ctx)


def build_qonto_tools(connectors: list[Connector]) -> list[Tool]:
    """The tools of each Qonto connector; paperwork only where it allows writes."""
    tools: list[Tool] = []
    for connector in connectors:
        tools.extend(_organisation_tools(Qonto(connector), connector.writes))
    return tools


def _organisation_tools(q: Qonto, writes: bool) -> list[Tool]:
    p, who = q.name, f"{q.label}, a Qonto business account"
    invoice_id = {"invoice_id": {"type": "string"}}
    tools = [
        Tool(
            name=f"{p}_help",
            description=(
                f"{who}: its read tools, one line each; with `tools`, their arguments. Call "
                f"it before {p}_read when unsure of a tool's arguments."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "tools": {
                        "type": "array",
                        "items": {"type": "string", "enum": list(READ_TOOLS)},
                    }
                },
            },
            handler=q.help,
            taints=True,
        ),
        Tool(
            name=f"{p}_read",
            description=(
                f"{who}, read-only: balances, transactions, invoices, quotes, credit notes, "
                f"clients ({p}_help lists the tools). Nothing here can pay or transfer."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "tool": {"type": "string", "enum": list(READ_TOOLS)},
                    "arguments": {"type": "object", "description": f"Its arguments ({p}_help)."},
                },
                "required": ["tool"],
            },
            handler=q.read,
            taints=True,
        ),
        Tool(
            name=f"{p}_invoice_pdf",
            description=f"{who}: a finalized client invoice's PDF, kept to share, save or attach.",
            input_schema={"type": "object", "properties": invoice_id, "required": ["invoice_id"]},
            handler=q.get_pdf,
            taints=True,
        ),
    ]
    if not writes:
        return tools
    register_attach_file(f"{p}_attach_file", q.label)
    return [
        *tools,
        Tool(
            name=f"{p}_attach_file",
            description=(
                f"{who}: attach a kept file (PDF, JPEG, PNG; list_saved_files) to a "
                "transaction: a receipt to a payment, or a client invoice to the payment "
                "received for it. Waits for the user's go."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "transaction_id": {"type": "string"},
                    "file_name": {"type": "string"},
                },
                "required": ["transaction_id", "file_name"],
            },
            handler=q.attach,
            describe=q.describe_attach,
            vet=q.vet_attach,
            needs_clean_turn=True,
            proposable=True,
            always_propose=True,
            pattern=q.attach_pattern,
            standing_ok=q.own_file,
        ),
        Tool(
            name=f"{p}_create_invoice_draft",
            description=(
                f"{who}: create a client invoice as a draft (never sent, still editable). "
                "Amounts excluding VAT; the account's IBAN is added by itself. Waits for the "
                "user's go."
            ),
            input_schema={
                "type": "object",
                "properties": _INVOICE_FIELDS,
                "required": ["client_id", "issue_date", "due_date", "items"],
            },
            handler=q.create_draft,
            describe=q.describe_draft,
            vet=_vet_draft,
            needs_clean_turn=True,
            proposable=True,
            always_propose=True,
        ),
        Tool(
            name=f"{p}_update_invoice_draft",
            description=(
                f"{who}: change a draft client invoice (only drafts can change). A 0 % line "
                "sent without vat_exemption_reason keeps the draft's current one. Waits for "
                "the user's go."
            ),
            input_schema={
                "type": "object",
                "properties": invoice_id | _INVOICE_FIELDS,
                "required": ["invoice_id"],
            },
            handler=q.update_draft,
            describe=q.describe_draft,
            vet=_vet_update,
            needs_clean_turn=True,
            proposable=True,
            always_propose=True,
        ),
        Tool(
            name=f"{p}_finalize_invoice",
            description=(
                f"{who}: finalize a draft client invoice (numbered, can't change after; Qonto "
                "does not send it), then share its PDF with the user. Only on the user's own "
                "request, and it waits for their go."
            ),
            input_schema={"type": "object", "properties": invoice_id, "required": ["invoice_id"]},
            handler=q.finalize,
            needs_user_request=True,
            describe=q.describe_finalize,
            vet=_vet_invoice,
            pin=q.pin,
            needs_clean_turn=True,
            proposable=True,
            always_propose=True,
        ),
        Tool(
            name=f"{p}_mark_invoice_paid",
            description=f"{who}: mark a client invoice paid, on the day it was paid.",
            input_schema={
                "type": "object",
                "properties": invoice_id
                | {"paid_at": {"type": "string", "description": "YYYY-MM-DD"}},
                "required": ["invoice_id"],
            },
            handler=q.mark_paid,
            describe=q.describe_paid,
            vet=_vet_invoice,
            pin=q.pin,
            needs_clean_turn=True,
            proposable=True,
            always_propose=True,
        ),
    ]
