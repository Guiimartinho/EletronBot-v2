"""What Home Assistant calls each thing, in each language."""

ENTITIES = {
    "en": {"message": "Message", "expression": "Expression", "move": "Move", "eyes": "Eyes", "display": "Display",
           "head": "Head", "body": "Body", "left_pitch": "Left arm: raise", "left_roll": "Left arm: open",
           "right_pitch": "Right arm: raise", "right_roll": "Right arm: open",
           "center": "Center", "motors": "Motors", "robot": "Connection", "trouble": "Blocked joints",
           "noticed": "Noticed", "held": "In somebody's hands"},
    "pt": {"message": "Mensagem", "expression": "Expressão", "move": "Movimento", "eyes": "Olhos", "display": "Tela",
           "head": "Cabeça", "body": "Corpo", "left_pitch": "Braço esq.: levantar", "left_roll": "Braço esq.: abrir",
           "right_pitch": "Braço dir.: levantar", "right_roll": "Braço dir.: abrir",
           "center": "Centralizar", "motors": "Motores", "robot": "Conexão", "trouble": "Juntas travadas",
           "noticed": "Percebeu", "held": "Na mão de alguém"},
}

# The move when there is none, and how the robot is connected.
STILL = {"en": "Still", "pt": "Parado"}
CONNECTED = {
    "en": {"usb": "USB", "emulated": "Emulated", "none": "No robot"},
    "pt": {"usb": "USB", "emulated": "Emulado", "none": "Sem robô"},
}

# The same words as the Studio's page (../../studio/ebstudio/web/js/i18n.js): a test compares them.
EXPRESSIONS = {
    "en": {"neutral": "Neutral", "excited": "Excited", "sad": "Sad", "angry": "Angry", "scared": "Scared", "disdain": "Disdain",
           "happy": "Happy", "surprised": "Surprised", "sleepy": "Sleepy", "asleep": "Asleep", "love": "In love", "wink": "Wink",
           "curious": "Curious", "thinking": "Thinking", "listening": "Listening", "suspicious": "Doubtful", "tired": "Tired",
           "dizzy": "Dizzy"},
    "pt": {"neutral": "Neutro", "excited": "Animado", "sad": "Triste", "angry": "Bravo", "scared": "Assustado", "disdain": "Desdém",
           "happy": "Feliz", "surprised": "Surpreso", "sleepy": "Com sono", "asleep": "Dormindo", "love": "Paixão", "wink": "Piscadela",
           "curious": "Curioso", "thinking": "Pensando", "listening": "Ouvindo", "suspicious": "Suspeito", "tired": "Cansado",
           "dizzy": "Tonto"},
}
MOVES = {
    "en": {"wave": "Wave", "yes": "Yes", "no": "No", "dance": "Dance", "celebrate": "Celebrate", "hug": "Hug", "stretch": "Stretch",
           "look-around": "Look around", "think": "Think", "sulk": "Sulk", "grumble": "Grumble", "sleep": "Sleep", "bow": "Bow",
           "march": "March"},
    "pt": {"wave": "Acenar", "yes": "Sim", "no": "Não", "dance": "Dançar", "celebrate": "Comemorar", "hug": "Abraçar",
           "stretch": "Espreguiçar", "look-around": "Olhar em volta", "think": "Pensar", "sulk": "Ficar triste",
           "grumble": "Resmungar", "sleep": "Dormir", "bow": "Reverência", "march": "Marchar"},
}
