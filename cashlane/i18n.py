"""French versions of every message the lane or a device driver can show
a customer. Each message is sent in both languages; the kiosk picks.

Exact sentences first, then patterns for the ones with values in them.
A message with no translation falls back to English (tests check that
every message the code can produce has one).
"""

import re

EXACT = {
    "This voucher is not valid or was already used.": "Ce bon n'est pas valable ou a déjà été utilisé.",
    "The machine is not taking cash right now.": "La caisse n'accepte pas d'espèces pour le moment.",
    "Not recognised. Please take it back.": "Non reconnu. Merci de le reprendre.",
    "This machine does not take this note.": "Cette caisse n'accepte pas ce billet.",
    "Not enough change in the machine for this one.": "Pas assez de monnaie dans la caisse pour celui-ci.",
    "Coin not recognised. Please take it back.": "Pièce non reconnue. Merci de la reprendre.",
    "Note returned: not recognised, or not taken right now.": "Billet rendu : non reconnu, ou non accepté pour le moment.",
    "Note returned.": "Billet rendu.",
    "The note slot is shut or busy. Wait a moment.": "Le lecteur de billets est fermé ou occupé. Patientez un instant.",
    "Sorry for the wait. Your payment is still here: carry on.": "Désolé pour l'attente. Votre paiement est conservé : vous pouvez continuer.",
    "Scan an item first": "Scannez d'abord un article",
    "Nothing left to pay": "Plus rien à payer",
    "Nothing to pay": "Rien à payer",
    "Nothing to pay by card": "Rien à payer par carte",
    "Something is still left to pay": "Il reste encore un montant à payer",
    "Cash already inserted. Pay the rest or cancel for a refund.": "Des espèces ont déjà été insérées. Payez le reste ou annulez pour être remboursé.",
    "No bagging scale is connected.": "Aucune balance d'ensachage n'est connectée.",
    "Bagging scale fault. Staff assistance needed.": "Anomalie de la balance d'ensachage. Veuillez appeler le personnel.",
    "Please place all scanned items in the bagging area.": "Veuillez déposer tous les articles scannés dans la zone d'ensachage.",
    "Unexpected item in the bagging area. Please remove it or call staff.": "Article inattendu dans la zone d'ensachage. Retirez-le ou appelez le personnel.",
    "Own bag can only be tared before scanning items.": "Votre sac personnel doit être posé avant de scanner les articles.",
    "Place your own bag on the bagging area first.": "Posez d'abord votre sac personnel dans la zone d'ensachage.",
    "Bag is too heavy to tare automatically. Please ask staff for help.": "Sac trop lourd pour une tare automatique. Veuillez appeler le personnel.",
    "Own bag registered. You can start scanning.": "Sac personnel enregistré. Vous pouvez scanner vos articles.",
    "Bagging weight approved by staff.": "Poids en zone d'ensachage validé par le personnel.",
    "Contactless limit is €50.00. Please insert your card and enter your PIN.": "Plafond sans contact de 50,00 € dépassé. Insérez votre carte et saisissez votre code PIN.",
    "Please enter a valid 4-digit card PIN.": "Veuillez saisir un code PIN valide à 4 chiffres.",
    "Unknown card payment method.": "Mode de paiement par carte inconnu.",
}

PATTERNS = [
    (r"Unknown item \((.+)\)\. Please ask for help\.", r"Article inconnu (\1). Merci de demander de l'aide."),
    (r"Voucher (\S+) applied: (.+)\.", r"Bon \1 appliqué : \2."),
    (r"Unexpected (.+) kept\. Voucher (\S+) issued\.", r"\1 reçu par erreur et conservé. Bon \2 émis."),
    (r"Card declined\. Try again, or use another way to pay\.", r"Carte refusée. Réessayez ou payez autrement."),
    (r"Coin returned \(validator code (\d+)\)\.", r"Pièce rendue (code du monnayeur \1)."),
    (r"Printer problem: please note your voucher code (\S+)\.", r"Problème d'imprimante : notez votre code de bon \1."),
    (r"Not possible right now: the basket is still open\.", r"Impossible pour le moment : le panier est encore ouvert."),
    (r"Not possible right now: a cash payment is in progress\.", r"Impossible pour le moment : un paiement en espèces est en cours."),
    (r"Not possible right now: a card payment is in progress\.", r"Impossible pour le moment : un paiement par carte est en cours."),
    (r"Not possible right now: change is being paid out\.", r"Impossible pour le moment : la monnaie est en train d'être rendue."),
    (r"Not possible right now: this sale is finished\.", r"Impossible pour le moment : cette vente est terminée."),
    (r"Cannot cancel right now: a card payment is in progress\.", r"Annulation impossible pour le moment : un paiement par carte est en cours."),
    (r"Cannot cancel right now: change is being paid out\.", r"Annulation impossible pour le moment : la monnaie est en train d'être rendue."),
    (r"Cannot cancel right now: this sale is finished\.", r"Annulation impossible pour le moment : cette vente est terminée."),
]


# Staff screen fault alerts.
STAFF_PATTERNS = [
    (r"Change payout: (.+)", None),  # prefix, translated around the inner text
    (r"Payout jammed at (\S+)", r"Rendu bloqué à \1"),
    (r"Hopper (\S+) jammed", r"Le monnayeur \1 s'est bloqué"),
    (r"Hopper (\S+) stopped with (\d+) unpaid", r"Le monnayeur \1 s'est arrêté avec \2 pièces non rendues"),
    (r"Hopper (\S+) not answering \((.*)\)", r"Le monnayeur \1 ne répond pas (\2)"),
    (r"No hopper for (\S+)", r"Aucun monnayeur pour \1"),
    (r"Coin validator not answering \((.*)\)", r"Le monnayeur d'entrée ne répond pas (\1)"),
    (r"Note validator not answering \((.*)\)", r"Le lecteur de billets ne répond pas (\1)"),
    (r"Note jammed: staff needed \(note safe in the cashbox path\)", r"Billet coincé : intervention nécessaire (billet hors de portée du client)"),
    (r"Note jammed: staff needed", r"Billet coincé : intervention nécessaire"),
    (r"Note cashbox full", r"Coffre à billets plein"),
    (r"Receipt printer out of paper", r"Imprimante de tickets sans papier"),
    (r"Receipt printer not answering", r"L'imprimante de tickets ne répond pas"),
    (r"Power lost during a card payment on sale (\S+)\. Check the card terminal before the customer pays again\.",
     r"Coupure pendant un paiement par carte (vente \1). Vérifiez le terminal avant que le client ne paie à nouveau."),
    (r"Power lost while paying change on sale (\S+)\. Count the hoppers and correct the levels\.",
     r"Coupure pendant le rendu de monnaie (vente \1). Comptez les monnayeurs et corrigez les niveaux."),
    (r"Sales log tampered or damaged at line (\d+): record changed after it was written",
     r"Journal des ventes modifié ou abîmé à la ligne \1 : enregistrement modifié après écriture"),
    (r"Sales log tampered or damaged at line (\d+): chain broken \(record removed or reordered\)",
     r"Journal des ventes modifié ou abîmé à la ligne \1 : chaîne rompue (enregistrement supprimé ou déplacé)"),
    (r"Sales log tampered or damaged at line (\d+): not valid JSON",
     r"Journal des ventes modifié ou abîmé à la ligne \1 : ligne illisible"),
    (r"Bagging scale overloaded", r"Balance d'ensachage en surcharge"),
    (r"Bagging scale load cell fault", r"Défaut du capteur de pesée d'ensachage"),
    (r"Unexpected weight in bagging area \(\+(\d+) g\)", r"Poids inattendu en zone d'ensachage (+\1 g)"),
]


def fr_staff(text: str) -> str:
    m = re.fullmatch(r"Change payout: (.+)", text)
    if m:
        return "Rendu de monnaie : " + fr_staff(m.group(1))
    m = re.fullmatch(r"Bagging scale: (.+)", text)
    if m:
        return "Balance d'ensachage : " + fr_staff(m.group(1))
    m = re.fullmatch(r"Hopper (\S+) stopped with (\d+) unpaid", text)
    if m:
        n = int(m.group(2))
        pieces = "pièce non rendue" if n == 1 else "pièces non rendues"
        return f"Le monnayeur {m.group(1)} s'est arrêté avec {n} {pieces}"
    for pattern, repl in STAFF_PATTERNS[1:]:
        if re.fullmatch(pattern, text):
            return re.sub(pattern, repl, text)
    return text


def fr(text: str) -> str:
    if text in EXACT:
        return EXACT[text]
    for pattern, repl in PATTERNS:
        if re.fullmatch(pattern, text):
            return re.sub(pattern, repl, text)
    return text


def has_french(text: str) -> bool:
    return fr(text) != text
