"""Dessine les tuiles de la démo : chiffres, lettres, héros et pièce."""
import sys

FONT = {
 "0":"3c666e76663c","1":"183818187e","2":"3c660c307e","3":"3c660c663c","4":"1c3c6c7e0c","5":"7e607c067c",
 "6":"3c607c663c","7":"7e060c1818","8":"3c663c663c","9":"3c663e063c",
 "A":"183c667e6666","B":"7c667c66667c","C":"3c6660603c","D":"786c666c78","E":"7e607c607e","F":"7e607c6060",
 "G":"3c606e663c","I":"3c1818183c","J":"1e0c0c6c38","L":"606060607e","M":"63777f6b6363","N":"66767e6e66",
 "O":"3c6666663c","P":"7c667c6060","R":"7c667c6c66","S":"3e603c067c","T":"7e18181818","U":"666666663c",
 "V":"6666663c18","X":"663c183c66",
}
tiles = bytearray(8192)

def put(i, p0, p1=bytes(8)):
    tiles[i*16:i*16+16] = bytes(p0).ljust(8, b"\0") + bytes(p1).ljust(8, b"\0")

for ch, h in FONT.items():
    put(ord(ch), bytes.fromhex(h))
put(1, bytes.fromhex("3c7effdbffc37e3c"), bytes.fromhex("00000024003c0000"))   # héros
put(2, bytes.fromhex("3c7ee7dbdbe77e3c"), bytes.fromhex("0018183c3c181800"))   # pièce
put(3, bytes.fromhex("ff818181818181ff"))                                      # bordure
open(sys.argv[1], "wb").write(tiles)
