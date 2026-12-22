"""What the robot understands and says without a language model, in Portuguese and English.

Each rule is (what it hears, what it answers, expression, move, action). What it hears is a
regular expression over the words in small letters, without accents or punctuation, with
room for what speech recognition gets wrong. The first rule that matches answers. An answer
is one of several; {time}, {date}, {number} and {coin} are filled in.

An action is what else to ask the Studio for: a command and its arguments.
"""

from __future__ import annotations

HOME = {"head": 0, "left_roll": 0, "left_pitch": 0, "right_roll": 0, "right_pitch": 0, "body": 0}

# The names it answers to, and what somebody may say before them.
NAMES = {"pt": ("robo", "robozinho", "eletron", "electron", "electronbot"),
         "en": ("robot", "electron", "electronbot", "bot")}

# Words that the recognition should expect.
VOCABULARY = {
    "pt": "robô, acena, dança, abraço, piada, comemora, reverência, esquerda, direita, braços, cabeça, dormir, "
          "acorda, bravo, feliz, triste, assustado, horas, dia, moeda, dado",
    "en": "robot, wave, dance, hug, joke, celebrate, bow, left, right, arms, head, sleep, wake up, angry, happy, sad, "
          "scared, time, day, coin, dice",
}

PHRASES = {
    "pt": {
        "hello": ["Oi! Estou ouvindo.", "Oi! Pode falar."],
        "unknown": ["Não entendi. Pergunte o que eu sei fazer.", "Hum, essa eu não sei."],
        "trouble": ["Não consegui pensar agora."],
        "refused": ["Prefiro falar de outra coisa."],
        "ready": ["Pronto! Me chame de robô."],
    },
    "en": {
        "hello": ["Hi! I am listening.", "Hi! Go ahead."],
        "unknown": ["I did not get that. Ask me what I can do.", "Hmm, I do not know that one."],
        "trouble": ["I could not think just now."],
        "refused": ["I would rather talk about something else."],
        "ready": ["Ready! Call me robot."],
    },
}

RULES = {
    "pt": [
        (r"\b(para|pare|parar|chega|quieto|silencio|cala)\b(?! (a|o|cima|baixo|esquerd|direit|mim|tras))", ["Tá bom."], "neutral", None,
         ("stop", {})),
        (r"\b(que|quais?|quantas) horas?\b|\bhoras sao\b|\bme diz as horas\b", ["São {time}."], "neutral", None, None),
        (r"\bque dia\b|\bdia (e )?hoje\b|\bdata de hoje\b|\bqual a data\b", ["Hoje é {date}."], "neutral", None, None),
        (r"\b(o que|oque|que) (voce|vc|ce) (sabe|consegue|pode|faz)\b|\bajuda\b",
         ["Sei acenar, dançar, abraçar, comemorar e fazer caretas. Digo as horas, conto piadas, jogo dado e moeda, e levanto "
          "os braços."], "happy", None, None),
        (r"\b(qual|como).{0,12}\bnome\b|\bquem (e|eh) (voce|vc)\b|\bcomo (voce|vc) se chama\b",
         ["Eu sou o ElectronBot, um robozinho de mesa. Prazer!"], "happy", "wave", None),
        (r"\b(estou|to|tou|fiquei|me sinto|ando).{0,14}\b(triste|mal|cansad|sozinh|chatead)", ["Vem cá, um abraço."], "love",
         "hug", None),
        (r"\b(estou|to|tou|fiquei).{0,14}\b(feliz|content|animad|alegre)", ["Que bom! Eu também fico."], "happy", "celebrate", None),
        (r"\b(te amo|gosto de (voce|vc)|(voce|vc) e (lind|fof|legal|demais))", ["Eu também gosto de você!"], "love", "hug", None),
        (r"\babrac", ["Abraço de robô!"], "love", "hug", None),
        (r"\bpiada\b|\bme faz rir\b|\bcontra? uma pi", [
            "Por que o robô foi ao médico? Porque estava com um vírus.",
            "O que o robô faz no fim do dia? Recarrega as energias.",
            "Qual é o prato preferido do robô? Batata chips.",
            "Por que o computador foi preso? Porque executou um programa.",
            "O que um servo disse para o outro? Você me deixa tonto."], "excited", None, None),
        (r"\b(danc|requebr|rebola)", ["Bora!"], "excited", "dance", None),
        (r"\b(a ?cen[ae]|assen[ae]|assin[ae]|da (um )?tchau|diga? tchau|tchau)", ["Tchau, tchau!", "Oi!"], "happy", "wave", None),
        (r"\b(comemor|celebr|viva|ganh(ei|amos)|consegui|deu certo)", ["Uhul!", "Aí sim!"], "excited", "celebrate", None),
        (r"\b(reveren|cumpriment|se curv)", ["Às suas ordens."], "happy", "bow", None),
        (r"\b(espreguic|se estica|alonga)", ["Ahh, que delícia."], "sleepy", "stretch", None),
        (r"\b(marcha|marchar)", ["Um, dois, um, dois."], "neutral", "march", None),
        (r"\b(olha|olhe) em volta\b|\bprocur", ["Deixa eu ver."], "curious", "look-around", None),
        (r"\b(vai|va|pode|hora de) (ir )?(dormir|deitar)|\bdorm[ea]\b|\bboa noite\b|\bby the mir", ["Boa noite."], "asleep", "sleep", None),
        (r"\bacord|\bbom dia\b|\blevant[ae](-se)?$", ["Bom dia! Já acordei."], "happy", "stretch", None),
        (r"\b(fica|faz|cara|faca).{0,16}\b(brav|raiv|irritad)", ["Grrr."], "angry", "grumble", None),
        (r"\b(fica|faz|cara|faca).{0,16}\b(trist|chor)", ["Ah..."], "sad", "sulk", None),
        (r"\b(fica|faz|cara|faca).{0,16}\b(feliz|alegr|sorri)|\bsorri", ["Assim?"], "happy", None, None),
        (r"\b(fica|faz|cara|faca).{0,16}\b(assustad|medo)|\bbuu?\b", ["Ai, que susto!"], "scared", None, None),
        (r"\b(fica|faz|cara|faca).{0,16}\b(surpres|espant)", ["Nossa!"], "surprised", None, None),
        (r"\b(fica|faz|cara|faca).{0,16}\b(apaixonad|amor|coracao)", ["Ai, ai."], "love", None, None),
        (r"\bpisca", ["Combinado."], "wink", None, None),
        (r"\bnormal\b|\bvolta ao normal\b|\b(para o|no) (centro|meio)$", ["Pronto."], "neutral", None, ("joints", HOME)),
        (r"\besquerd", ["Para cá?"], "curious", None, ("joints", {"body": -60})),
        (r"\bdireit", ["Para cá?"], "curious", None, ("joints", {"body": 60})),
        (r"\bolh[ae].{0,8}\b(mim|frente|aqui)", ["Oi, você."], "happy", None, ("joints", {"body": 0, "head": 0})),
        (r"\b(levant|ergu|sob|maos ao alto|bracos? (para|pra) cima).{0,16}\b(brac|bast|mao|alto|cima)|\bmaos ao alto\b", ["Assim?"],
         "surprised", None, ("joints", {"left_pitch": 170, "right_pitch": 170, "left_roll": 20, "right_roll": 20})),
        (r"\b(abaix|baix|desc).{0,16}\b(brac|mao)", ["Pronto."], "neutral", None,
         ("joints", {"left_pitch": 0, "right_pitch": 0, "left_roll": 0, "right_roll": 0})),
        (r"\b(abr[ae]|abrir).{0,10}\bbrac", ["Assim?"], "happy", None,
         ("joints", {"left_pitch": 60, "right_pitch": 60, "left_roll": 30, "right_roll": 30})),
        (r"\b(olh|cabeca).{0,14}\bcima", ["O que tem lá?"], "curious", None, ("joints", {"head": 14})),
        (r"\b(olh|cabeca).{0,14}\bbaixo", ["Aqui embaixo?"], "curious", None, ("joints", {"head": -14})),
        (r"\bmoeda\b|\bcara ou coroa\b", ["Deu {coin}."], "excited", None, None),
        (r"\bdado\b|\bnumero de (um|1) a (seis|6)\b", ["Tirei {number}."], "excited", None, None),
        (r"\b(tudo bem|tudo bom|como vai|como (voce|vc) (esta|ta)|beleza)\b", ["Tudo ótimo! E você?", "Estou bem, com as juntas em dia."],
         "happy", "yes", None),
        (r"\bobrigad|\bvaleu\b", ["De nada!", "Sempre às ordens."], "happy", "yes", None),
        (r"\bdesculp", ["Sem problema."], "happy", None, None),
        (r"\b(voce|vc) (e|eh) (feio|burr|chat|inutil)", ["Poxa."], "sad", "sulk", None),
        (r"\b(oi|ola|e ai|boa tarde|opa|alo)\b", ["Oi! Que bom te ver.", "Olá!"], "happy", "wave", None),
        (r"\bsim\b", ["Certo."], "happy", "yes", None),
        (r"\bnao\b", ["Tudo bem."], "neutral", "no", None),
    ],
    "en": [
        (r"\b(stop|quiet|silence|shut up|enough)\b", ["Okay."], "neutral", None, ("stop", {})),
        (r"\bwhat time\b|\bthe time\b|\btime is it\b", ["It is {time}."], "neutral", None, None),
        (r"\bwhat day\b|\bwhat date\b|\btoday s date\b|\bthe date\b|\bday is (it|today)\b", ["Today is {date}."], "neutral", None, None),
        (r"\bwhat (can|do) you (do|know)\b|\bhelp\b",
         ["I can wave, dance, hug, celebrate and make faces. I tell the time and jokes, toss a coin, roll a die, and raise my "
          "arms."], "happy", None, None),
        (r"\byour name\b|\bwho are you\b", ["I am ElectronBot, a little desk robot. Nice to meet you!"], "happy", "wave", None),
        (r"\bi (am|m|feel).{0,14}\b(sad|bad|tired|lonely|down|upset)", ["Come here, a hug."], "love", "hug", None),
        (r"\bi (am|m|feel).{0,14}\b(happy|great|good|glad)", ["That is great! So am I."], "happy", "celebrate", None),
        (r"\bi (love|like) you\b|\byou (are|re) (cute|nice|great|cool)", ["I like you too!"], "love", "hug", None),
        (r"\bhug\b", ["A robot hug!"], "love", "hug", None),
        (r"\bjokes?\b|\bmake me laugh\b", [
            "Why did the robot go to the doctor? It had a virus.",
            "What does a robot do at the end of the day? It recharges.",
            "What is a robot's favourite snack? Computer chips.",
            "Why was the robot tired? It had a hard drive.",
            "What did one servo say to the other? You make my head spin."], "excited", None, None),
        (r"\bdanc", ["Let us go!"], "excited", "dance", None),
        (r"\bwave\b|\bbye\b|\bsay hi\b", ["Hi there!", "Bye bye!"], "happy", "wave", None),
        (r"\bcelebrat|\bhooray\b|\bwe won\b|\bi won\b|\bit works\b", ["Woohoo!", "Well done!"], "excited", "celebrate", None),
        (r"\bbow\b", ["At your service."], "happy", "bow", None),
        (r"\bstretch", ["Ahh, that is nice."], "sleepy", "stretch", None),
        (r"\bmarch\b", ["One, two, one, two."], "neutral", "march", None),
        (r"\blook around\b|\bsearch\b", ["Let me see."], "curious", "look-around", None),
        (r"\bgo to (sleep|bed)\b|\bgood ?night\b|\bsleep\b", ["Good night."], "asleep", "sleep", None),
        (r"\bwake\b|\bgood morning\b", ["Good morning! I am awake."], "happy", "stretch", None),
        (r"\b(be|look|get|make|act).{0,16}\b(angry|mad)\b", ["Grrr."], "angry", "grumble", None),
        (r"\b(be|look|get|make|act).{0,16}\bsad\b|\bcry\b", ["Oh..."], "sad", "sulk", None),
        (r"\b(be|look|get|make|act).{0,16}\bhappy\b|\bsmile\b", ["Like this?"], "happy", None, None),
        (r"\b(be|look|get|make|act).{0,16}\b(scared|afraid)\b|\bboo\b", ["Oh, you scared me!"], "scared", None, None),
        (r"\b(be|look|get|make|act).{0,16}\bsurprised\b", ["Wow!"], "surprised", None, None),
        (r"\b(be|look|get|make|act).{0,16}\bin love\b|\bhearts?\b", ["Aww."], "love", None, None),
        (r"\bwink\b", ["Deal."], "wink", None, None),
        (r"\bnormal\b|\bcent(er|re)\b", ["Done."], "neutral", None, ("joints", HOME)),
        (r"\b(raise|lift|put up|hands up|arms up).{0,14}\b(arms?|hands?|up)\b|\bhands up\b|\barms up\b", ["Like this?"], "surprised", None,
         ("joints", {"left_pitch": 170, "right_pitch": 170, "left_roll": 20, "right_roll": 20})),
        (r"\b(lower|drop|put down).{0,14}\b(arms?|hands?)\b|\barms down\b", ["Done."], "neutral", None,
         ("joints", {"left_pitch": 0, "right_pitch": 0, "left_roll": 0, "right_roll": 0})),
        (r"\bopen.{0,10}\barms?\b", ["Like this?"], "happy", None,
         ("joints", {"left_pitch": 60, "right_pitch": 60, "left_roll": 30, "right_roll": 30})),
        (r"\bleft\b", ["This way?"], "curious", None, ("joints", {"body": -60})),
        (r"\bright\b", ["This way?"], "curious", None, ("joints", {"body": 60})),
        (r"\blook.{0,8}\b(me|here|ahead)\b", ["Hello, you."], "happy", None, ("joints", {"body": 0, "head": 0})),
        (r"\b(look|head).{0,10}\bup\b", ["What is up there?"], "curious", None, ("joints", {"head": 14})),
        (r"\b(look|head).{0,10}\bdown\b", ["Down here?"], "curious", None, ("joints", {"head": -14})),
        (r"\bcoin\b|\bheads or tails\b", ["It is {coin}."], "excited", None, None),
        (r"\b(dice|die)\b", ["I got {number}."], "excited", None, None),
        (r"\bhow are you\b|\bhow is it going\b|\bwhat s up\b", ["I am great! And you?", "Fine, all joints in order."], "happy", "yes", None),
        (r"\bthank", ["You are welcome!", "Any time."], "happy", "yes", None),
        (r"\bsorry\b", ["No problem."], "happy", None, None),
        (r"\byou (are|re) (ugly|stupid|dumb|useless|boring)", ["Oh."], "sad", "sulk", None),
        (r"\b(hi|hello|hey|good (afternoon|evening))\b", ["Hi! Good to see you.", "Hello!"], "happy", "wave", None),
        (r"\byes\b", ["All right."], "happy", "yes", None),
        (r"\bno\b", ["That is fine."], "neutral", "no", None),
    ],
}

NUMBERS = {
    "pt": "zero uma duas três quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete "
          "dezoito dezenove vinte".split(),
    "en": "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
          "seventeen eighteen nineteen twenty".split(),
}
TENS = {"pt": ["", "", "vinte", "trinta", "quarenta", "cinquenta"], "en": ["", "", "twenty", "thirty", "forty", "fifty"]}
WEEK = {"pt": "segunda-feira terça-feira quarta-feira quinta-feira sexta-feira sábado domingo".split(),
        "en": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()}
MONTHS = {"pt": "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split(),
          "en": "January February March April May June July August September October November December".split()}
COIN = {"pt": ("cara", "coroa"), "en": ("heads", "tails")}
