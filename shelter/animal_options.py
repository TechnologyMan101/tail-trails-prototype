"""Editable suggestions, not breed identification or a population ranking.

Reference pools: https://www.akc.org/most-popular-breeds/
https://cfa.org/cat-talk/most-popular-breeds-for-2024/
Domestic coat-length types and mixed breeds are included for shelter intake.
"""

BREEDS = {
    "Dog": [
        "French Bulldog",
        "Labrador Retriever",
        "Golden Retriever",
        "German Shepherd Dog",
        "Poodle",
        "Dachshund",
        "Beagle",
        "Rottweiler",
        "Bulldog",
        "German Shorthaired Pointer",
        "Pembroke Welsh Corgi",
        "Australian Shepherd",
        "Yorkshire Terrier",
        "Cavalier King Charles Spaniel",
        "Doberman Pinscher",
        "Boxer",
        "Miniature Schnauzer",
        "Cane Corso",
        "Shih Tzu",
        "Great Dane",
        "Siberian Husky",
        "Bernese Mountain Dog",
        "Pomeranian",
        "Boston Terrier",
        "Havanese",
        "English Springer Spaniel",
        "Shetland Sheepdog",
        "Chihuahua",
        "Border Collie",
        "Mixed Breed",
    ],
    "Cat": [
        "Domestic Shorthair",
        "Domestic Medium Hair",
        "Domestic Longhair",
        "Maine Coon",
        "Ragdoll",
        "Persian",
        "Exotic Shorthair",
        "British Shorthair",
        "Devon Rex",
        "Abyssinian",
        "Scottish Fold",
        "Sphynx",
        "Siberian",
        "Russian Blue",
        "Bengal",
        "Siamese",
        "Norwegian Forest Cat",
        "Oriental Shorthair",
        "Birman",
        "Burmese",
        "Tonkinese",
        "Turkish Angora",
        "Turkish Van",
        "Manx",
        "Cornish Rex",
        "Selkirk Rex",
        "Balinese",
        "Somali",
        "Mixed Breed",
    ],
}
PATTERNS = [
    "Solid",
    "Bicolor",
    "Tricolor",
    "Tabby",
    "Classic Tabby",
    "Mackerel Tabby",
    "Spotted",
    "Ticked",
    "Tortoiseshell",
    "Calico",
    "Colorpoint",
    "Tuxedo",
    "Brindle",
    "Merle",
    "Roan",
    "Sable",
    "Saddle",
    "Piebald",
    "Harlequin",
    "Masked",
]
COLORS = [
    "Black",
    "White",
    "Blue/Gray",
    "Red/Orange",
    "Tan",
    "Cream",
    "Brown",
    "Silver",
]
INTAKES = [
    (s, s)
    for s in (
        "Stray",
        "Owner Surrender",
        "Animal Control",
        "Transfer",
        "Seizure",
        "Other",
    )
]
YES_NO_UNKNOWN = [(s, s) for s in ("Yes", "No", "Unknown")]
TEMPERAMENTS = ["Friendly", "Shy", "Anxious", "Aggressive"]
GOOD_WITH = ["Dogs", "Cats", "Children"]

ENERGY_LEVELS = [(s, s) for s in ("Low", "Medium", "High")]
