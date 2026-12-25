import unittest
import numpy as np
from PIL import Image
from color_tools import ColorTools
from color_processing import dominant_color,analyse_sample


class ColorProcessingTests(unittest.TestCase):
    def test_dominant_matches_existing_math(self):
        rng=np.random.default_rng(2026)
        images=[Image.new('RGB',(120,68),color) for color in ((0,0,0),(255,255,255),(128,128,128),(40,80,240),(255,0,0))]
        images.extend(Image.fromarray(rng.integers(0,256,(68,120,3),dtype=np.uint8)) for _ in range(20))
        for image in images:self.assertEqual(dominant_color(image),ColorTools.analyse_screen_color(image))
    def test_average_edge_and_dark_handling(self):
        image=Image.new('RGB',(120,68),(100,150,200))
        for algorithm in ('Средний цвет кадра','Цвет по краям'):
            self.assertEqual(analyse_sample(image,algorithm,True,[1,2,3]),(100,150,200))
            self.assertEqual(analyse_sample(Image.new('RGB',(120,68)) ,algorithm,True,[1,2,3]),(1,2,3))
            self.assertEqual(analyse_sample(Image.new('RGB',(120,68)) ,algorithm,False,[1,2,3]),(0,0,0))


if __name__=='__main__':unittest.main(verbosity=2)
