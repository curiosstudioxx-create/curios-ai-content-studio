"""Essai réel de la chaîne voix -> sous-titres -> MP4 (sans la 3D). Ignoré si les outils manquent."""
import importlib.util, pathlib, shutil, subprocess, sys, tempfile, unittest, wave
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "agents"))
import produire as P


@unittest.skipUnless(shutil.which("ffmpeg") and importlib.util.find_spec("edge_tts"), "ffmpeg ou edge-tts absent")
class Video(unittest.TestCase):
    def test_voix_et_montage(self):
        plans = [{"texte": "Dans cette ville, tout le monde court, sauf Mathéo."}, {"texte": "Mamie lève les bras."}]
        with tempfile.TemporaryDirectory() as d:
            P.SORTIE = pathlib.Path(d)
            P.voix(plans)
            with wave.open(str(P.SORTIE / "voix.wav")) as w:
                self.assertEqual((w.getframerate(), w.getnchannels()), (P.HZ, 1))
            (P.SORTIE / "images").mkdir()
            n = sum(p["images"] for p in plans)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"color=s=540x960:r={P.FPS}",
                            "-frames:v", str(n), str(P.SORTIE / "images" / "%05d.png")], check=True)
            P.sous_titres(plans)
            P.monter()
            self.assertGreater((P.SORTIE / "video.mp4").stat().st_size, 10000)


if __name__ == "__main__":
    unittest.main()
