"""Default dish imagery: keyword -> SVG placeholder under /static/food/.

Custom uploads live under /static/uploads/ and are stored on
MenuItem.image_url; when image_url is NULL the serializer falls back to
these SVGs, so dishes without a custom photo always render the current art.
"""

# keyword (substring, lowercase) -> image file under /static/food/
IMAGE_MAP = [
    ("ramen", "ramen"), ("burger", "burger"), ("fries", "fries"), ("fry", "fries"),
    ("onion rings", "fries"), ("soda", "drink"), ("iced tea", "drink"), ("drink", "drink"),
    ("horchata", "drink"), ("agua fresca", "drink"), ("melon soda", "drink"),
    ("milkshake", "milkshake"), ("shake", "milkshake"),
    ("pizza", "pizza"), ("pasta", "pasta"), ("penne", "pasta"), ("linguine", "pasta"),
    ("alfredo", "pasta"), ("lasagna", "pasta"), ("ravioli", "pasta"), ("cacio", "pasta"),
    ("spaghetti", "pasta"), ("tacos", "taco"), ("taco", "taco"), ("burrito", "burrito"),
    ("quesabirria", "taco"), ("salad", "salad"), ("caesar", "salad"), ("greek", "salad"),
    ("harvest", "bowl"), ("power bowl", "bowl"), ("bowl", "bowl"), ("poke", "bowl"),
    ("sushi", "japanese"), ("teriyaki", "japanese"), ("donburi", "japanese"),
    ("katsu", "japanese"), ("curry", "japanese"), ("gyoza", "japanese"), ("edamame", "japanese"),
    ("mochi", "dessert"), ("brisket", "bbq"), ("ribs", "bbq"), ("pulled pork", "bbq"),
    ("bbq", "bbq"), ("smoked", "bbq"), ("sandwich", "sandwich"), ("club", "sandwich"),
    ("tiramisu", "dessert"), ("panna cotta", "dessert"), ("cannoli", "dessert"),
    ("cobbler", "dessert"), ("pudding", "dessert"), ("churros", "dessert"),
    ("ice cream", "dessert"), ("gelato", "dessert"), ("dessert", "dessert"),
    ("coffee", "coffee"), ("espresso", "coffee"), ("latte", "coffee"),
    ("croissant", "pastry"), ("pastry", "pastry"), ("danish", "pastry"),
]


def image_for(name: str) -> str:
    """Keyword-matched SVG placeholder for a dish name."""
    n = name.lower()
    for kw, img in IMAGE_MAP:
        if kw in n:
            return f"/static/food/{img}.svg"
    return "/static/food/plate.svg"
