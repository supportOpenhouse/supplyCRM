"""The two papers of the forms as HTML (Forms utils/pdf-template.js, invoice-template.js; their styles are templates/*.css, unchanged) and HTML -> PDF
with headless Chromium, as Forms did. The logo is inside the page, so it shows in a tab, a PDF and a mail alike."""
from __future__ import annotations

import json
from base64 import b64encode
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from html import escape
from pathlib import Path

HERE = Path(__file__).parent / "templates"
LOGO = "data:image/png;base64," + b64encode((HERE / "logo.png").read_bytes()).decode()
CSS = {n: (HERE / f"{n}.css").read_text() for n in ("receipt", "invoice")}
HEAD = """<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>{title}</title>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>
{css}</style></head>
<body><div class="page">
  <div class="print-bar"><button onclick="window.print()">Print / Save as PDF</button></div>"""
RECEIPT_COLS = ("uid", "first_name", "last_name", "owner_broker_name", "co_owner", "contact_no", "city", "society_name", "tower_no", "unit_no", "configuration", "floor",
                "area_sqft", "registry_status", "occupancy_status", "key_handover_date", "guaranteed_sale_price", "total_deposit", "performance_guarantee",
                "refundable_deposit", "deal_token_amount", "deal_model", "seller_brokerage_pct", "seller_brokerage_gst_inclusive", "initial_period",
                "rent_payable_initial_period", "grace_period", "rent_payable_grace_period", "has_loan", "outstanding_loan", "bank_name_loan", "loan_pay_willingness",
                "documents_available", "cheque_bank_name", "cheque_account_number", "cheque_ifsc", "deal_bank_name", "deal_bank_account_number", "deal_ifsc_code",
                "deal_neft_reference", "deal_transfer_date")
DOCS = ("Allotment Letter issued by the Builder", "Possession Letter/Certificate by the Builder", "Builder Buyer Agreement", "Conveyance Deed/Sub Lease Deed/Sale Deed")


def render(html: str) -> bytes:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])
        try:
            page = browser.new_page()
            page.set_content(html, wait_until="networkidle", timeout=15000)
            page.evaluate("() => document.fonts.ready.then(() => 0)")
            return page.pdf(format="A4", print_background=True, margin={"top": "10mm", "bottom": "10mm", "left": "12mm", "right": "12mm"})
        finally:
            browser.close()


# ---------------------------------------------------------------- values, written as Forms wrote them

def number(v) -> Decimal | None:
    """JavaScript's Number(): None for text that isn't one."""
    try:
        n = Decimal(str(v).strip() or "0") if v is not None else None
    except ArithmeticError:
        return None
    return n if n is not None and n.is_finite() else None


def plain(n, places: int = 3) -> str:
    """85.5 / 85, at most `places` decimals."""
    s = f"{Decimal(str(n)).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP):f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def inr(n) -> str:
    """12,34,567"""
    whole, _, rest = plain(n).lstrip("-").partition(".")
    head, tail = whole[:-3], whole[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return ("-" if Decimal(str(n)) < 0 else "") + tail + (f".{rest}" if rest else "")


def rupees(v) -> str:
    return f"₹ {inr(n)}" if (n := number(v)) else "—"


def _short(v) -> str:
    n = number(v)
    if not n:
        return "—"
    return f"₹ {plain(n / 10 ** 7, 4)} Crores" if n >= 10 ** 7 else f"₹ {plain(n / 10 ** 5, 4)} Lakhs" if n >= 10 ** 5 else rupees(n)


def _lakhs(v) -> str:
    n = number(v)
    return "—" if not n else f"₹ {plain(n / 100, 4)} Crores" if n >= 100 else f"₹ {plain(n, 4)} Lakhs"


def day(d) -> str:
    return f"{d.day:02d} {'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[d.month - 1]} {d.year}" if isinstance(d, date) else "—"


def _today() -> str:
    return day(datetime.now(timezone(timedelta(hours=5, minutes=30))))


def esc(v) -> str:
    return escape(str(v)) if v else ""


def owner_name(p: dict, empty: str) -> str:
    return p.get("owner_broker_name") or " ".join(filter(None, (p.get("first_name"), p.get("last_name")))) or empty


def _documents(raw) -> list[str]:
    """The column holds a JSON list, sometimes wrapped twice, its names with spaces around."""
    for _ in range(2):
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                return []
    return [d.strip() for d in raw if isinstance(d, str)] if isinstance(raw, list) else []


# ---------------------------------------------------------------- Form 3: the deal terms ("Token Request" mail's PDF)

def receipt_html(p: dict) -> str:
    g = p.get
    owner = owner_name(p, "—")
    first = g("first_name") or owner.split(" ")[0] or "Owner"
    brokerage = g("deal_model") == "Brokerage"
    pct = number(g("seller_brokerage_pct")) if g("seller_brokerage_pct") not in (None, "") else None
    pct = plain(pct, 6) if pct is not None else None
    have = _documents(g("documents_available"))
    available, missing = [d for d in DOCS if d in have], [d for d in DOCS if d not in have]

    def val(v, cls=""):
        return '<div class="f-value empty">—</div>' if not v or v == "null" else f'<div class="f-value {cls}">{esc(v)}</div>'

    def field(label, inner):
        return f'<div class="field"><div class="f-label">{label}</div>{inner}</div>'

    def text(label, inner):         # already HTML
        return field(label, f'<div class="f-value">{inner}</div>')

    def pill(v, kind):
        return f'<span class="pill {kind}">{esc(v)}</span>' if v else "—"

    def grid(cols, *fields, top=True):
        return f'<div class="field-grid col{cols}"{" style=" + chr(34) + "margin-top:4px" + chr(34) if top else ""}>{"".join(fields)}</div>'

    def section(name):
        return f'<div class="section-label">{name}</div>'

    def card(label, value, more=""):
        return f'<div class="deposit-card"><div class="d-label">{label}</div><div class="d-val">{value}</div>{more}</div>'

    def period(label, days, rent):
        if not days:
            return "<div></div>"
        return text(label, f"{days} days" + (f" → {rupees(rent)}/mo" if rent and rent != "N/A" else ""))

    def documents(names, cls, box):
        short = [d.replace("issued by the Builder", "").replace("/Certificate by the Builder", "").strip() for d in names]
        return f'<div class="doc-grid">{"".join(f"""<div class="{cls}"><div class="{box}"></div>{esc(d)}</div>""" for d in short)}</div>'

    if brokerage:
        gst = f"GST is included in {pct}%" if g("seller_brokerage_gst_inclusive") is True else f"GST will be charged on {pct}%"
        note = f'<div style="font-size:10px;color:var(--muted);margin-top:2px">{gst}</div>' if pct else ""
        cards = f'<div class="deposit-grid" style="grid-template-columns:1fr">{card("Service Fee", f"{pct}%" if pct else "—", note)}</div>'
    else:
        refundable = card("Refundable Deposit (₹)", rupees(g("refundable_deposit"))) if number(g("refundable_deposit")) else ""
        cards = (f'<div class="deposit-grid {"cols-3" if refundable else "cols-2"}">{card("Total Deposit (₹)", rupees(g("total_deposit")))}'
                 f'{card("Performance Guarantee (₹)", rupees(g("performance_guarantee")))}{refundable}</div>')
    occupancy, registry = g("occupancy_status"), g("registry_status")
    price = g("guaranteed_sale_price")
    body = [
        cards,
        section("Seller Details"),
        grid(2, text("Owner Name", esc(f"{owner} & {g('co_owner')}" if g("co_owner") else owner)), field("Contact", val(g("contact_no"), "mono")), top=False),
        section("Property Details"),
        grid(4, field("City", val(g("city"))), field("Society", val(g("society_name"))), field("Tower", val(g("tower_no"))), field("Unit", val(g("unit_no"))), top=False),
        grid(3, field("Config", val(g("configuration"))), field("Floor", val(g("floor"))), field("Area (sqft)", val(inr(g("area_sqft")) if g("area_sqft") else None))),
        grid(2, text("Registry Status", pill(registry, "green" if registry == "Registered" else "gold")),
             text("Occupancy Status", pill(occupancy, {"Vacant": "gold", "Tenant": "red"}.get(occupancy, "green")))),
        grid(2, text("Key Handover Date", day(g("key_handover_date"))), '<div class="field"></div>') if g("key_handover_date") else "",
        section("Deal Terms"),
        grid(2, "" if brokerage else text("Token Amount", _short(g("deal_token_amount"))), text("Guaranteed Sale Price", _lakhs(price)),
             "<div></div>" if brokerage else "", top=False),
        grid(2, period("Initial Period", g("initial_period"), g("rent_payable_initial_period")), period("Grace Period", g("grace_period"), g("rent_payable_grace_period")))
        if g("initial_period") or g("grace_period") else "",
    ]
    if g("has_loan") != "No" and (g("outstanding_loan") or g("bank_name_loan") or g("loan_pay_willingness")):
        pays = g("loan_pay_willingness")
        body += [section("Loan Details"), grid(3, field("Outstanding Loan", val(rupees(g("outstanding_loan")) if g("outstanding_loan") else None)),
                                               field("Bank (Loan)", val(g("bank_name_loan"))), text("Seller to Pay?", pill(pays, "green" if pays == "Yes" else "red")), top=False)]
    if available:
        body += [section("Documents Available"), documents(available, "doc-item", "doc-box checked")]
    if missing:
        body += [section("Documents Missing"), documents(missing, "doc-item missing", "doc-box")]
    if any(g(c) for c in ("cheque_bank_name", "cheque_account_number", "cheque_ifsc", "deal_bank_name", "deal_bank_account_number", "deal_ifsc_code")):
        body += [section("Seller Bank Details"), grid(3, field("Bank Name", val(g("cheque_bank_name") or g("deal_bank_name"))),
                                                      field("Account Number", val(g("cheque_account_number") or g("deal_bank_account_number"), "mono")),
                                                      field("IFSC Code", val(g("cheque_ifsc") or g("deal_ifsc_code"), "mono")), top=False)]
    if g("deal_neft_reference"):
        body += [section("Token Transaction"), f"""<div class="token-strip">
    <div class="token-icon"><svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"/></svg></div>
    <div class="token-info"><div class="t-title">Token Paid — {esc(g("deal_bank_name") or "Bank")}</div><div class="t-ref">NEFT Ref: {esc(g("deal_neft_reference"))}</div></div>
    <div class="token-date"><div class="td-label">Transfer Date</div><div class="td-val">{day(g("deal_transfer_date"))}</div></div>
  </div>"""]
    footer = """<div class="footer">
    <div><div class="footer-brand">Avano Technologies Private Limited</div>
      <div class="footer-cin">CIN: U68200HR2024PTC123116 | VentureX, Unit No. 202 &amp; 202A, Silverton Tower, Sector 50, Golf Course Extension Road, Gurugram 122018</div></div>
    <div class="footer-note"><br><a href="https://www.openhouse.in" style="color:var(--muted);text-decoration:none">www.openhouse.in</a></div>
  </div>"""
    withhold = ("Should any discrepancies or unavailability of required documents arise during the document verification process, "
                "Openhouse reserves the right to withhold execution of the agreement.")
    terms = [withhold if brokerage else f"{withhold} In such an event, the advance token paid will be refunded to Openhouse in full.",
             "All charges related to the Society NOC shall be the sole responsibility of the seller and must be settled at the time of ownership transfer."]
    if not brokerage:
        terms.append("If the owner decides to cancel the deal after receipt of token, the owner needs to refund the token in the company’s bank account within 03 (three)"
                     " calendar days, failing which there will be a penalty charged ₹1000 per day of delay beyond 03 days from the date of intimation of such cancellation.")
    terms += ["To facilitate maximum visits to your property, Openhouse will install a smart lock on your property for digital access at no cost to you.",
              "Openhouse is committed to facilitating a seamless, transparent, and mutually beneficial transaction."]
    head = HEAD.replace("{title}", f"– {esc(g('uid'))}").replace("{css}", CSS["receipt"])
    price_block = f'<div class="price-block"><div class="price-label">Guaranteed Sale Price</div><div class="price-val">{_lakhs(price)}</div></div>' if price else ""
    return f"""{head}
  <div class="page-1-content">
  <div class="p1-body">
  <div class="header">
    <div class="brand"><img src="{LOGO}" alt="Openhouse" style="height:36px"><span class="brand-name"></span></div>
    <div class="header-right"><div class="receipt-tag"></div><div class="receipt-date">Generated: {_today()}</div></div>
  </div>
  <div class="greeting-strip">
    <div class="greeting-left"><div class="hi">Hello, <strong>{esc(first)}</strong></div><div class="sub">Here are the agreed deal terms for your property.</div></div>
    {price_block}
  </div>
  {chr(10).join(filter(None, body))}
  </div>{footer}
  </div><div class="page-2-content" style="page-break-before:always">
    <div class="p2-body">
      {section("Terms &amp; Conditions")}
      <div class="terms-wrap"><h4>Please read carefully</h4>
        <ul class="terms-list">{"".join(f"<li>{t}</li>" for t in terms)}</ul>
      </div>
    </div>
    {footer}
  </div></div></body></html>"""


# ---------------------------------------------------------------- Form 9: "Total Deposit"

def invoice_html(p: dict) -> str:
    g = p.get

    def amount(v):
        n = number(v)
        return "—" if not n else f"₹ {(n / 10 ** 7).quantize(Decimal('0.01'), ROUND_HALF_UP)} Crores" if n >= 10 ** 7 else rupees(n)
    token, rest = amount(g("deal_token_amount")), amount(g("remaining_amount"))
    total = amount((number(g("deal_token_amount")) or 0) + (number(g("remaining_amount")) or 0))
    account = esc(g("deal_bank_account_number") or g("cheque_account_number") or "—")
    paid_on = day(g("deal_transfer_date"))
    head = HEAD.replace("{title}", f"Total Deposit – {esc(g('uid'))}").replace("{css}", CSS["invoice"])

    def line(name, ref, value):
        return (f'<tr><td><strong>{name}</strong><br><span class="mono">via A/C {account}</span></td><td><span class="mono">{ref}</span></td>'
                f"<td>{paid_on}</td><td>{value}</td></tr>")

    def row(name, value, cls=""):
        return f'<div class="inv-totals-row{cls}"><span class="tl">{name}</span><span class="tv">{value}</span></div>'
    return f"""{head}
  <div class="inv-header">
    <div>
      <div class="inv-brand"><img src="{LOGO}" alt="Openhouse" style="height:40px"><span class="inv-co"></span></div>
      <div class="inv-addr">Avano Technologies Private Limited<br>VentureX, Unit No. 202 &amp; 202A, Silverton Tower,<br>Sector 50, Golf Course Extension Road, Gurugram 122018</div>
    </div>
    <div class="inv-title-block"><div class="inv-title">TOTAL<br>DEPOSIT</div></div>
  </div>
  <div class="owner-section">
    <div class="owner-label">Owner Details</div>
    <div class="owner-name">{esc(owner_name(p, "—"))}</div>
    <div class="owner-detail">
      {esc(g("contact_no"))}<br>
      {esc(g("unit_no"))}{", Tower " + esc(g("tower_no")) if g("tower_no") else ""}, {esc(g("society_name"))}
    </div>
  </div>
  <table class="inv-table">
    <thead><tr><th>Description</th><th>NEFT Reference</th><th>Transfer Date</th><th>Amount</th></tr></thead>
    <tbody>
      {line("Token Amount", esc(g("deal_neft_reference") or "—"), token)}
      {line("Remaining Amount", "—", rest)}
    </tbody>
  </table>
  <div class="inv-totals">
    <div class="inv-totals-box">
      {row("Token Amount", token)}
      {row("Remaining Amount", rest)}
      {row("Total Amount Paid", total, " total")}
    </div>
  </div>
  <div style="text-align:center;margin-top:16px">
    <span class="inv-status">PAID — Both payments received</span>
  </div>
</div></body></html>"""
