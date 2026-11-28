# TeleprompterOne

Teleprompter per teatro con regia (PC) e gobbo (secondo schermo).

## Avvio
    pip install -r requirements.txt
    python main.py            # oppure: python main.py spettacolo.tpr

## Formato dei testi
    [MARCO]
    Ciao, /+ come +\ stai?       <- /+ +\  grassetto
    /* Entra da sinistra *\      <- /* *\  sfondo giallo

    [ANNA]                       <- riga vuota = spazio
    Bene.


    [MARCO]                      <- due righe vuote = piu' spazio

## Tasti
Spazio start/pausa, frecce su/giu velocita, +/- carattere, frecce sx/dx indietro/avanti,
N/P file, M modalita' (controllata / schermo uguale), T contorno, G mostra-nascondi gobbo,
F regia a schermo intero, Ctrl+S salva progetto, Ctrl+O apri progetto.

## Linux
Se Qt non parte: sudo apt install libxcb-cursor0
