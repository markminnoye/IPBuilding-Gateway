# Dimmer toggle: snelheid 000, 001 en 030 (2026-12-23)

**Module:** IP0300PoE op `10.10.1.40`, ch2, family `54`, gateway 1.10.1.
**Methode:** zes frames via raw send, telkens ongeveer 10 s later een statusquery `I2000000`. Een waarnemer keek naar de lamp. Niets is getimed.

| Frame | Schakelt (uit en weer aan) volgens de statusquery | Waarneming |
|-------|------|------------|
| `T2991000` | ja | geen verschil met `001` |
| `T2991001` | ja | geen verschil met `000` |
| `T2991030` | ja | zichtbaar vertraagd, in beide richtingen |

**Gevolg:** de laatste drie cijfers van `T` zijn een snelheid, zoals bij `S`/`C`. `001` is veilig als toggle voor family `54`.

**Niet getest:** `S`/`C` met `001` op deze module, andere modules en andere kanalen.
