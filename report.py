import io, datetime
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, PageBreak, Spacer
from reportlab.graphics.shapes import Drawing, String
from reportlab.graphics.charts.barcharts import VerticalBarChart
import numpy as np

def build(df, name, s):
    st = getSampleStyleSheet(); P = lambda t, k="BodyText": Paragraph(escape(str(t)), st[k])
    def table(rows):
        return Table([[P(c) for c in r] for r in rows], repeatRows=1, hAlign="LEFT",
            style=[("GRID",(0,0),(-1,-1),.4,colors.grey),("BACKGROUND",(0,0),(-1,0),colors.HexColor("#dbe5ff")),("VALIGN",(0,0),(-1,-1),"TOP")])
    fmt = lambda v: "-" if v is None else f"{v:,.2f}"
    nums = s["numeric"][:6]; miss = {c: n for c, n in s["missing_by_column"].items() if n}
    out = {c: n for c, n in s["anomalies"].items() if n}
    story = [Spacer(1,180), P("SmartData AI analysis report","Title"), P(name,"Heading2"),
        P(f"Generated {datetime.date.today():%d %B %Y}"), P("Developed by Mallela Obul Reddy"), PageBreak()]
    H = lambda t: story.append(P(t,"Heading2"))
    H("Executive summary"); story.append(P(f"The dataset has {s['rows']:,} rows and {s['cols']} columns, with {s['missing']} missing cells, {s['duplicates']} duplicate rows and a quality score of {s['quality']}%."))
    H("Data quality"); story.append(P("Score = 100 x (1 - share of missing cells - share of duplicate rows). It does not check validity or consistency."))
    H("Missing values"); story.append(table([["Column","Missing cells"],*miss.items()]) if miss else P("No missing values found."))
    H("Statistics")
    if nums:
        story.append(table([["Column","Mean","Median","Min","Max","Outliers"]]+[[c]+[fmt(s["stats"][c][k]) for k in ("mean","50%","min","max")]+[s["anomalies"][c]] for c in s["numeric"]]))
        H("Correlation"); story.append(table([["",*nums]]+[[a]+[fmt(s["correlation"][a][b]) for b in nums] for a in nums]))
        if len(s["numeric"])>6: story.append(P("Only the first 6 numeric columns are shown in the correlation table and charts."))
        for c in nums:
            v = df[c].replace([np.inf,-np.inf],np.nan).dropna()
            if v.empty: continue
            counts, edges = np.histogram(v, bins=8)
            d = Drawing(450,170); b = VerticalBarChart(); b.x, b.y, b.width, b.height = 40,30,390,110
            b.data = [counts.tolist()]; b.categoryAxis.categoryNames = [f"{e:,.4g}" for e in edges[:-1]]
            b.valueAxis.valueMin = 0; b.bars[0].fillColor = colors.HexColor("#2563eb")
            d.add(b); d.add(String(40,155,f"Distribution of {c} (labels show where each bin starts)",fontSize=10)); story.append(d)
    else: story.append(P("There are no numeric columns, so numeric statistics and charts are omitted."))
    H("Recommendations")
    tips = []
    if miss: tips.append("Review missing values before relying on totals or averages.")
    if s["duplicates"]: tips.append("Check whether duplicate rows are real repeats before removing them.")
    if out: tips.append("Verify outliers (IQR rule) in: " + ", ".join(out) + ". They may be correct values.")
    story += [P(t) for t in tips or ["No quality actions were triggered by these checks."]]
    H("Limitations"); story.append(P("Results are descriptive. Correlation does not show causation. This report does not include forecasts or AI-written insights."))
    def page(c, doc):
        c.setFont("Helvetica",8); c.drawString(72,810,"SmartData AI"); c.drawRightString(523,30,f"Page {doc.page}")
    buf = io.BytesIO(); SimpleDocTemplate(buf).build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()
