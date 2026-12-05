
from pathlib import Path
from app.services.code_graph import parse_file_structure

javascript = """
const coin = document.getElementById("coin");
const result = document.getElementById("result");

function flipCoin() {
    coin.classList.add("flip");
}

button.addEventListener("click", flipCoin);
"""

html = "<script>" + javascript + "</script>"

data = parse_file_structure(Path("index.html"), html)

for chunk in data.chunks:
    print("\nTYPE:", chunk.symbol_type)
    print("NAME:", chunk.symbol_name)
    print("CODE:", chunk.content)
