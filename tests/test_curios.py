import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "agents"))
from director3d import diriger

HISTOIRE = ("Mathéo arrive devant la mairie. Il aperçoit une foule.  Le maire annonce une nouvelle… "
            "Tout le monde court vers le restaurant ! Mathéo prend un carton. Il sort dans la rue. Il pose le carton.")


class Test(unittest.TestCase):
    def test_texte_intact_et_continuite(self):
        b = diriger(HISTOIRE)
        p = b["plans"]
        self.assertEqual(b["histoire_originale"], HISTOIRE)
        self.assertEqual(" ".join(x["texte"] for x in p).split(), HISTOIRE.split())
        self.assertEqual([x["lieu"] for x in p], ["place_mairie"] * 3 + ["miam_burger"] * 2 + ["rue_commercante"] * 2)
        self.assertEqual(p[1]["personnages"], ["matheo", "habitant_1", "habitant_2", "habitant_3"])  # "Il" + foule
        self.assertEqual(p[4]["carton"], {"porteur": "matheo"})
        self.assertEqual(p[5]["carton"], {"porteur": "matheo"})
        self.assertEqual(p[6]["carton"], {"lieu": "rue_commercante"})

    def test_personnage_inconnu_refuse(self):
        with self.assertRaises(ValueError):
            diriger("Bonjour.", persos_defaut=["inconnu"])


if __name__ == "__main__":
    unittest.main()
