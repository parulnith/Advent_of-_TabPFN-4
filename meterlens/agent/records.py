"""Read-only browsing and Excel export of the synthetic fleet's recorded history."""
from io import BytesIO
import pandas as pd
from flask import Blueprint, abort, render_template, request, send_file
from agent import fleet

records = Blueprint("records", __name__)
SHEETS = {"readings":"Half-hour readings", "monthly":"Monthly history",
          "service":"Service events", "connections":"Connections", "network":"Network demand"}
COLUMNS = {
    "connections": {"meter_id":"Meter", "declared_use":"Registered use", "connection_type":"Connection",
                    "connected_phase":"Phases", "sanctioned_kw":"Sanctioned kW", "phase_limit_a":"Phase limit (A)", "area":"Area"},
    "monthly": {"month":"Month", "device":"Device no.", "age_months":"Age (months)", "kwh":"Energy (kWh)",
                "dropouts":"Communication gaps", "self_checks":"Self-check alerts", "repairs":"Repairs",
                "idle_days":"Idle days", "shared_intervals":"Shared outage intervals", "stalled_intervals":"Stalled intervals"},
    "service": {"date":"Date", "device":"Device no.", "cause":"Service reason", "replaced":"Replaced"},
    "network": {"date":"Date", "peak_mw":"Peak (MW)", "energy_mwh":"Energy (MWh)",
                "measured_c":"High (°C)", "high_c":"Forecast high (°C)", "weekend":"Weekend", "holiday":"Holiday"}
}
DAYS = fleet.DATES.strftime("%Y-%m-%d").tolist()


def params():
    meter=request.args.get("meter",fleet.IDS[0])
    day=request.args.get("day",DAYS[-1])
    sheet=request.args.get("sheet","readings")
    if meter not in fleet.IDS or day not in DAYS or sheet not in SHEETS:
        abort(400)
    return meter,day,sheet


def table(sheet,meter,day=None):
    if sheet=="readings":
        raw=fleet.readings()[fleet.IDS.tolist().index(meter)]
        if day:
            raw=raw[DAYS.index(day)]
        frame=pd.DataFrame(raw.reshape(-1,7).astype(float).round(4),
                           columns=["R (V)","Y (V)","B (V)","R (A)","Y (A)","B (A)","Energy (kWh)"])
        frame.insert(0,"Interval start",pd.date_range(day or DAYS[0],periods=len(frame),freq="30min"))
        frame.insert(0,"Meter",meter)
        return frame
    name="fleet_accounts" if sheet=="connections" else sheet
    df=pd.read_csv(fleet.ROOT/(name+".csv"),keep_default_na=False)
    if sheet in ("monthly","service"):
        df=df.loc[df.meter_id==meter].copy()
    if sheet=="service":
        df["cause"]=df.cause.str.replace("_"," ").str.capitalize()
        df["replaced"]=df.replaced.map({True:"Yes",False:"No"})
    columns=COLUMNS[sheet]
    return df[list(columns)].rename(columns=columns)


@records.get("/data")
def browse():
    meter,day,sheet=params()
    df=table(sheet,meter,day)
    info=table("connections",meter).set_index("Meter").loc[meter]
    if sheet=="readings":
        df["Interval start"]=df["Interval start"].dt.strftime("%H:%M")
    if sheet in ("network","monthly","service"):
        df=df.iloc[::-1]
    return render_template("records.html",sheet=sheet,meter=meter,day=day,
                           days=DAYS,meters=fleet.IDS,sheets=SHEETS,info=info,
                           fields=df.columns,rows=df.round(4).itertuples(index=False,name=None),count=len(df))


@records.get("/data.xlsx")
def workbook():
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    meter,_,_=params()
    out=BytesIO()
    with pd.ExcelWriter(out,engine="openpyxl") as writer:
        for key,title in SHEETS.items():
            frame=table(key,meter)
            if key in ("monthly","service"):
                frame.insert(0,"Meter",meter)
            frame.to_excel(writer,sheet_name=title,index=False)
            ws=writer.sheets[title]
            ws.freeze_panes="C2" if key=="readings" else "B2"
            ws.auto_filter.ref=ws.dimensions
            ws.row_dimensions[1].height=24
            for cell in ws[1]:
                cell.font=Font(bold=True,color="FFFFFF")
                cell.fill=PatternFill("solid",fgColor="103437")
                ws.column_dimensions[get_column_letter(cell.column)].width=max(17,len(cell.value)+6)
    out.seek(0)
    return send_file(out,download_name=f"MeterLens-{meter}.xlsx",as_attachment=True,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
