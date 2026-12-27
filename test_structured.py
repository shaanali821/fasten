import unittest
from passages import extract


class StructuredTests(unittest.TestCase):
    def test_span(self):
        html = b'<table><tr><th rowspan="2">City</th><th colspan="2">Count</th></tr><tr><th>Old</th><th>New</th></tr><tr><td>Delhi</td><td>2</td><td>3</td></tr></table>'
        self.assertIn('City | Old | New\nDelhi | 2 | 3', extract(html, 'text/html')[2][0][2])

    def test_chart(self):
        html = b'<figure><svg><title>Orders</title><text>May: 24</text></svg></figure>'
        self.assertIn(('chart', 'Orders', 'Orders\nMay: 24'), extract(html, 'text/html')[2])

    def test_figure_caption_not_double_counted(self):
        from passages import Passage, order_passages
        image = Passage("1", "chart", "1903 Nobel Prize diploma", "1903 Nobel Prize diploma")
        text = Passage("2", "section", "Nobel Prizes", "The Nobel Prize in Physics was shared in 1903.")
        self.assertEqual(order_passages([image, text], "Nobel Prize")[0], text)
        self.assertEqual(order_passages([image, text], "Nobel Prize image")[0], image)
        chart = Passage("3", "chart", "Orders", "Orders\nApril 18\nMay 20")
        self.assertEqual(order_passages([text, chart], "May orders")[0], chart)
