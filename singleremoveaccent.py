import sys
import unicodedata
import re

def remove_accents(text):
    return ''.join(
        char for char in unicodedata.normalize('NFD', text)
        if unicodedata.category(char) != 'Mn'
    )

def convert_to_lowercase(text):
    return text.lower()

def clean_word(text):
    return re.sub(r'\.|,|-|·|᾽|;|’|\'|᾿', '', text)

if len(sys.argv) != 2:
    print(f"Usage: python3 {sys.argv[0]} <filename>")
    sys.exit(1)

filen = sys.argv[1]

try:
    with open(filen, 'r', encoding='utf-8') as file:
        content = file.read()

    plain_content = remove_accents(content)
    lowercase_content = convert_to_lowercase(plain_content)
    content = clean_word(lowercase_content)

    with open(filen + '-', 'w', encoding='utf-8') as file:
        file.write(content)

    print(f"Accents removed and saved to {filen}-")

except FileNotFoundError:
    print(f"Error: File not found at {filen}")
    sys.exit(1)

