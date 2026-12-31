"""Whole-word boundaries for Korean dictionary spellings and grammatical suffixes."""
import re

# Accept the complete grammatical suffix, never an arbitrary word merely beginning
# with a particle (e.g. 제니퍼, 민희진티). A separate honorific also ends a name.
PARTICLE = re.compile(r'(?:님|씨|들)?(?:한테서|에게서|에서부터|으로부터|에서|에게|한테|께서|으로써|으로서|으로|'
                      r'까지|부터|마저|조차|처럼|보다|하고|이랑|랑|마다|밖에|만큼|이라도|라도|'
                      r'이라는|라는|이라고|라고|이란|란|이며|이고|이면서|인|이던|였던|'
                      r'입니다|이었습니다|이었어요|이었어|이었다고|이었다|였다고|였어요|였어|였다|이에요|예요|에요|'
                      r'이다|이네요|네요|인가요|인가|일까|일지|일|이라|라|이야|야|이|가|은|는|을|를|'
                      r'도|와|과|의|만|에|로|께|엔|든지|든|이나|나|요){0,3}')


def word_char(c):
    return c.isalnum() or c == '_'


def right_bound(text, end):
    if end == len(text) or not word_char(text[end]):
        return True
    stop = end + 1
    while stop < len(text) and word_char(text[stop]):
        stop += 1
    return PARTICLE.fullmatch(text[end:stop]) is not None


def whole_form(text, start, end):
    return (not start or not word_char(text[start-1])) and right_bound(text, end)
