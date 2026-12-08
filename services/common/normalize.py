# Aduce un text la o singură formă de scriere, fără să-i schimbe înțelesul.
# Același cuvânt scris în două feluri („ţintă” și „țintă”) ar fi, pentru
# căutare, două cuvinte diferite. Diacriticele rămân.

import re

# Ce caracter devine ce:
#   ș și ț cu sedilă (forma veche) devin cele cu virgulă (forma corectă);
#   ligaturile (un singur caracter care arată ca două litere lipite) devin
#   literele lor.
CHARACTERS = str.maketrans(
    {
        "ş": "ș", "Ş": "Ș", "ţ": "ț", "Ţ": "Ț",
        "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl",
    }
)  # fmt: skip

# Cuvânt rupt la capăt de rând: literă mică, cratimă, sfârșit de rând, literă
# mică. Literele nu fac parte din potrivire, deci rămân în text.
BROKEN_WORD = re.compile(r"(?<=[a-zăâîșț])-[ \t]*\n(?=[a-zăâîșț])")


def normalize(text: str) -> str:
    # Întâi caracterele, ca tiparul de mai sus să găsească ș și ț cu virgulă.
    text = text.translate(CHARACTERS)
    # Cratima și sfârșitul de rând dispar: „trata-\nment” devine „tratament”.
    return BROKEN_WORD.sub("", text)
