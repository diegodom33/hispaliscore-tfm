from datetime import datetime

class Monitor:

    def __init__(self):

        self.fecha_inicio = datetime.now()

        self.fecha_fin = None

        self.steps = []

    def finish(self):

        self.fecha_fin = datetime.now()

    def add(
        self,
        proceso,
        estado,
        detalle,
        tiempo,
        registros=None
    ):

        self.steps.append({
            "proceso": proceso,
            "estado": estado,
            "detalle": detalle,
            "tiempo": tiempo,
            "registros": registros
        })