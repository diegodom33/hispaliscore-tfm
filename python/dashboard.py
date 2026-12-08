from pathlib import Path


def generar_dashboard(monitor):

    duracion_total = (
        monitor.fecha_fin -
        monitor.fecha_inicio
    ).total_seconds()

    total_registros = sum(
        paso.get("registros", 0) or 0
        for paso in monitor.steps
    )

    html = f"""
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<title>
Carga HispaliScore
</title>
<style>
body {{

    font-family: Arial, sans-serif;
    margin: 30px;
    background: #f4f6f8;
}}
h1 {{
    color: #003366;
}}
.card {{
    background: white;
    padding: 20px;
    margin-bottom: 20px;
    border-radius: 10px;
    box-shadow: 0 2px 8px rgba(0,0,0,0.1);
}}

table {{
    width: 100%;
    border-collapse: collapse;
    background: white;
}}

th {{
    background: #003366;
    color: white;
    padding: 12px;
}}

td {{
    padding: 10px;
    border: 1px solid #ddd;
}}

.ok {{
    color: green;
    font-weight: bold;
}}

.warning {{
    color: orange;
    font-weight: bold;
}}

.error {{
    color: red;
    font-weight: bold;
}}

.success-box {{
    background: #dff0d8;
    padding: 15px;
    border-radius: 8px;
    margin-bottom: 20px;
}}

</style>
</head>
<body>
<h1>
HispaliScore · Carga de datos en Oracle
</h1>
<div class="card">
<h2>
Información de la ejecución
</h2>
<p>
<b>Fecha inicio:</b>
{monitor.fecha_inicio.strftime("%d/%m/%Y %H:%M:%S")}
</p>
<p>
<b>Fecha fin:</b>
{monitor.fecha_fin.strftime("%d/%m/%Y %H:%M:%S")}
</p>
<p>
<b>Duración total:</b>
{duracion_total:.2f} segundos
</p>
<p>
<b>Pasos ejecutados:</b>
{len(monitor.steps)}
</p>
</div>
<div class="success-box">
<h3>
📊 Resumen de ejecución
</h3>
<p>
<b>Total registros procesados:</b>
{total_registros}
</p>
</div>
<div class="card">
<h2>
Detalle del pipeline
</h2>
<table>
<tr>
    <th>Paso</th>
    <th>Estado</th>
    <th>Tiempo (seg.)</th>
    <th>Registros</th>
    <th>Detalle</th>
</tr>
"""
    for paso in monitor.steps:
        html += f"""
<tr>
<td>
{paso["proceso"]}
</td>
<td class="{paso["estado"].lower()}">
{paso["estado"]}
</td>
<td>
{paso["tiempo"]:.2f}
</td>
<td>
{paso.get("registros", "-")}
</td>
<td>
{paso["detalle"]}
</td>
</tr>
"""
    html += """
</table>
</div>
</body>
</html>
"""
    carpeta = Path(__file__).parent / "html"
    carpeta.mkdir(exist_ok=True)
    (carpeta / "dashboard.html").write_text(html, encoding="utf-8")
    print("Dashboard generado:", carpeta / "dashboard.html")