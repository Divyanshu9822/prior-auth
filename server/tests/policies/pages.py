"""Made-up pages laid out like Medicare's."""

BASE = "https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=99999"
FILLER = "Other care was tried first. Results are written down each time. " * 5


def row(version: int, starts: str, ends: str, status: str, here: bool) -> str:
    link = (
        f'<span id="lblPublicVersionsView{version}">You are here</span>'
        if here
        else f'<a id="hplPublicVersionsView{version}" href="/x?ver={version}">View</a>'
    )
    return f"<tr><td>01/01/2026</td><td>{starts} - {ends}</td><td>{status}</td><td>{link}</td></tr>"


def page(rules: str, note: str, here: int, versions: tuple[int, ...] = (7, 4)) -> str:
    rows = "".join(
        row(
            v, f"0{n + 1}/09/2026", "N/A" if n == 0 else "02/08/2026",
            "Currently in Effect" if n == 0 else "Superseded", v == here,
        )
        for n, v in enumerate(versions)
    )  # fmt: skip
    return f"""<html><script>var x = "Associated Documents Attachments";</script><body>
      <ul><li>LCD Information</li><li>Document Information</li><li>CMS National Coverage Policy</li>
      <li>Associated Documents</li><li>Attachments</li></ul><div>SUPERSEDED</div>
      <h2>LCD Information</h2><h3>Document Information</h3><p>Ending date 01/01/2026</p>
      <h3>CMS National Coverage Policy</h3><p>{rules}</p><p>{FILLER}</p>
      <h3>Revision History Information</h3><p>{note}</p>
      <h2>Associated Documents</h2><h3>Attachments</h3><p>N/A</p>
      <table>{rows}</table><form>Send email</form></body></html>"""


OLD_RULES = "Pain for three months is needed. A repeat needs better pain or movement for at least six months."
NEW_RULES = "Pain for three months is needed. A repeat needs better pain for at least six months or better movement."
OLD_PAGE = page(OLD_RULES, "First version.", 4)
NEW_PAGE = page(NEW_RULES, "Six months removed. First version.", 7)
