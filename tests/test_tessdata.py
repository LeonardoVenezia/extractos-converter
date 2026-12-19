"""El ayudante de datos de idioma de tesseract: lo que se puede probar sin red."""
import os
import tempfile
import unittest

from extractos import tessdata


class Ayudante(unittest.TestCase):
    def test_verify_detecta_archivo_cambiado(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "spa.traineddata")
            with open(p, "wb") as f:
                f.write(b"contenido")
            self.assertTrue(tessdata.verify(p, tessdata.sha256(p)))
            self.assertFalse(tessdata.verify(p, "0" * 64))
            self.assertFalse(tessdata.verify(os.path.join(d, "no-existe"), "0" * 64))

    def test_copia_configs_y_la_fuente_de_la_capa_de_texto(self):
        """Sin 'configs' y 'pdf.ttf' dentro de TESSDATA_PREFIX, tesseract falla o escribe un PDF sin texto:
        el ayudante tiene que llevarse las dos cosas del sistema."""
        with tempfile.TemporaryDirectory() as sistema, tempfile.TemporaryDirectory() as destino:
            for name in ("eng.traineddata", "osd.traineddata", "pdf.ttf"):
                with open(os.path.join(sistema, name), "wb") as f:
                    f.write(b"x")
            for name in ("configs", "tessconfigs"):
                os.makedirs(os.path.join(sistema, name))
                with open(os.path.join(sistema, name, "txt"), "w") as f:
                    f.write("config")
            viejo_files, viejo_dirs = tessdata.FILES, tessdata.SYSTEM_TESSDATA
            tessdata.FILES, tessdata.SYSTEM_TESSDATA = {}, (sistema,)
            try:
                quedaron = tessdata.ensure(destino, log=lambda *_: None)
            finally:
                tessdata.FILES, tessdata.SYSTEM_TESSDATA = viejo_files, viejo_dirs
            self.assertEqual(quedaron, ["configs", "eng.traineddata", "osd.traineddata", "pdf.ttf",
                                        "tessconfigs"])
            self.assertTrue(os.path.isfile(os.path.join(destino, "configs", "txt")))


if __name__ == "__main__":
    unittest.main()
