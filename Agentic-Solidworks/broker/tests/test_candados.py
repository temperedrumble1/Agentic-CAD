"""Los candados de prueba_en_vivo.py bloquean cierres, rutas protegidas del usuario y rutas fuera del sandbox."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prueba_en_vivo as pv   # noqa: E402

SB = pv.SANDBOX_RAIZ / "agentic-prueba-a"


class Candados(unittest.TestCase):
    def test_permitido(self):
        pv.candado("part.create_parametric", {"path": str(SB / "x.SLDPRT")}, SB)

    def test_bloquea(self):
        casos = [("documents.close_all_owned", {}), ("documents.close_safe", {"path": str(SB / "x.SLDPRT")}),
                 ("documents.close_discard", {"path": str(SB / "x.SLDPRT")}), ("flow.qualify", {}),
                 ("document.save", {"path": r"C:\Proyecto\cad\RED_R2_v9.SLDASM"}),
                 ("document.save", {"path": str(SB / "DIAGRAMA_R2.SLDDRW")}),
                 ("document.save", {"path": r"C:\OtroProyecto\pieza.SLDPRT"}),
                 ("document.save", {"path": str(SB) + r"-otro\x.SLDPRT"}),
                 ("document.save", {"path": str(SB / ".." / "agentic-prueba-b" / "x.SLDPRT")})]
        for op, args in casos:
            with self.assertRaises(pv.Abortar, msg=(op, args)):
                pv.candado(op, args, SB)


if __name__ == "__main__":
    unittest.main()
