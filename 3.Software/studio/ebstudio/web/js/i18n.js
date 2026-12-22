// The page's words, in English and Portuguese. Elements ask for theirs with data-i18n (the
// text), data-i18n-label (aria-label and tooltip) and data-i18n-placeholder.

export const WORDS = {
  en: {
    expressions: 'Expressions', moves: 'Moves', eyes: 'Eye colour', white: 'White',
    custom_color: 'Another colour', picture: 'Picture…', picture_off: 'Back to the eyes',
    joints: 'Joints', motors: 'Motors', center: 'Center', both_arms: 'Move both arms together',
    motors_off: 'The motors are off: the joints can be moved by hand.',
    head: 'Head', body: 'Body', left_arm: 'Left arm', right_arm: 'Right arm', raise: 'raise', open: 'open',
    tilt: 'tilt', turn: 'turn',
    view_home: 'Default view', view_front: 'Front', view_side: 'Side', view_back: 'Back', xray: 'See inside',
    hint: 'Take the robot by the head, the body or an arm and move it. Drag the background to turn around it.',
    hint_head: 'Head: up and down tilts it, sideways turns the body', hint_body: 'Body: drag sideways to turn it',
    hint_left: 'Left arm: up and down raises it, sideways opens it',
    hint_right: 'Right arm: up and down raises it, sideways opens it',
    drop: 'Drop a picture or a move here',
    new_move: 'New', play: 'Play', stop: 'Stop', record: 'Record', recording: 'Stop recording', add_pose: 'Add pose',
    delete_pose: 'Delete pose', loop: 'Repeat', save: 'Save', delete_move: 'Delete move', export: 'Export',
    title: 'Name of the move', untitled: 'New move', recorded: 'Recording', editing: 'Editing the pose at {t} s',
    empty: 'Move the robot, then press “Add pose”. Do it again for each pose of the move, or press “Record” and just move it.',
    saved: 'Saved: {name}', deleted: 'Deleted: {name}', undo: 'Undo', replaced: 'You were editing another move.',
    offline: 'The Studio is not running', connecting: 'Connecting…', emulated: 'Emulated robot', usb: 'Robot on USB',
    phone: 'Phone', door: 'Let other devices in', door_help: 'Your phone, or any device on your network, can move the robot too. If the system asks, allow it on private networks.',
    door_scan: 'Point the phone’s camera at it, on the same Wi-Fi. Or type this address:',
    door_lock: 'Whoever has this address moves the robot. Turning it off lets everyone out, and changes the key.',
    shut: 'No access to the computer',
    robot: 'Robot', use_usb: 'Use the robot on USB', use_emulated: 'Use the emulated robot',
    no_robot: 'No robot', blocked: 'blocked', missing: 'no answer',
    blocked_help: 'Something was in the way of this joint, and it stopped pushing. Free it and move it again.',
    missing_help: 'The servo of this joint does not answer: check its cable.', fps: '{n} frames/s', language: 'Language', nothing_moved: 'Nothing was recorded',
    modes: 'Modes', react: 'React to you', react_help: 'It looks at your hand, waves back, and feels it when you lift it or shake it.',
    noticed: 'It noticed: {what}', try_it: 'With the emulated robot, try:',
    no_senses: 'This robot’s firmware does not say what it feels', no_gestures: 'Its gesture sensor does not answer: check the cable in its chest',
    no_motion: 'Its motion sensor does not answer: check the cable in its chest',
    camera_n: 'Camera {n}', camera_demo: 'No camera: a demonstration',
    app_mimic: 'Imitate you', mimic_help: 'The robot does as you do, seen by the camera. The picture does not leave this computer.',
    starting: 'Starting…', models: 'Downloading its models (22 MB)…', no_models: 'The models could not be downloaded',
    following: 'It is following you', nobody: 'It sees nobody', no_camera: 'The camera does not answer',
    needs: 'To use it, install: {command}',
    app_voice: 'Voice assistant', voice_help: 'Say “robot” and what you want. What you say is understood on this computer.',
    voice_help_claude: 'What you say to the robot goes to Anthropic as text. It uses your account, and is paid.',
    voice_help_local: 'What you say is understood on this computer, by a model you downloaded (Ollama and the like).',
    brain_offline: 'Commands, no internet', brain_local: 'Local model (Ollama)', brain_claude: 'Claude (your account, paid)',
    app_events: 'React to the computer', events_help: 'It dances to the music, tells of notifications, and sleeps while you are away.',
    source_presence: 'You leaving', source_music: 'Music', source_notifications: 'Notifications', source_clock: 'Hours',
    source_load: 'Heavy work', source_battery: 'Battery', watching: 'It is watching', dancing: 'It is dancing', sleeping: 'It sleeps until you come back', nothing_to_watch: 'This computer has none of these',
    field_calendar: 'Calendar', calendar_example: 'address or .ics file', no_calendar: 'The calendar cannot be read; the rest works',
    app_home: 'Home Assistant', home_help: 'Your smart home sees the robot and gives it orders, through its MQTT broker.',
    field_broker: 'Broker', broker_example: 'homeassistant.local', field_user: 'User', user_example: 'if it asks for one', field_password: 'Password', password_example: '',
    connecting: 'Connecting…', at_home: 'Connected to the broker', no_broker: 'The broker does not answer at this address', broker_refused: 'The broker refused the user or the password',
    waiting: 'Say “robot” and what you want', attentive: 'It is listening to you', voice_models: 'Downloading its models (547 MB)…',
    no_microphone: 'No microphone answers', no_local_model: 'No local model answers: open Ollama and download one',
    no_claude: 'Install it with “pip install anthropic” and sign in with “ant auth login”, or set ANTHROPIC_API_KEY',
    alone: 'On its own', alone_help: 'What it shows with no computer, besides its own face: your pictures, GIFs and videos, on the microSD card in its head.',
    card_size: 'Card of {size}, {free} free', emulated_card: 'The emulated robot’s card is emptied when it is closed',
    no_card: 'There is no card in its head, or its file system is not FAT32', card_full: 'It does not fit on the card',
    old_firmware: 'This robot’s firmware shows nothing from a card: it needs version 3.1 or later', no_clips: 'There is nothing on the card yet',
    when: 'When', now_and_then: 'Now and then', clip_file: 'Picture, GIF or video…', clip_now: 'What it shows now',
    preparing: 'Getting it ready…', sending: 'On its way to the robot: {n} %', kept: 'On the card: {name}', remove: 'Delete', sure: 'Sure?',
    remove_clip: 'Delete {name}',
    face: { neutral: 'Neutral', excited: 'Excited', sad: 'Sad', angry: 'Angry', scared: 'Scared', disdain: 'Disdain',
      happy: 'Happy', surprised: 'Surprised', sleepy: 'Sleepy', asleep: 'Asleep', love: 'In love', wink: 'Wink',
      curious: 'Curious', thinking: 'Thinking', listening: 'Listening', suspicious: 'Doubtful', tired: 'Tired', dizzy: 'Dizzy' },
    event: { up: 'Hand up', down: 'Hand down', left: 'Hand to the left', right: 'Hand to the right', near: 'Hand coming near',
      away: 'Hand going away', clockwise: 'Clockwise circle', counterclockwise: 'Counterclockwise circle', wave: 'Wave',
      picked_up: 'Lifted', put_down: 'Put down', shaken: 'Shaken' },
    move: { wave: 'Wave', yes: 'Yes', no: 'No', dance: 'Dance', celebrate: 'Celebrate', hug: 'Hug', stretch: 'Stretch',
      'look-around': 'Look around', think: 'Think', sulk: 'Sulk', grumble: 'Grumble', sleep: 'Sleep', bow: 'Bow',
      march: 'March' },
  },
  pt: {
    expressions: 'Expressões', moves: 'Movimentos', eyes: 'Cor dos olhos', white: 'Branco',
    custom_color: 'Outra cor', picture: 'Imagem…', picture_off: 'Voltar aos olhos',
    joints: 'Juntas', motors: 'Motores', center: 'Centralizar', both_arms: 'Mover os dois braços juntos',
    motors_off: 'Os motores estão desligados: dá para mover as juntas com a mão.',
    head: 'Cabeça', body: 'Corpo', left_arm: 'Braço esquerdo', right_arm: 'Braço direito', raise: 'levantar',
    open: 'abrir', tilt: 'inclinar', turn: 'girar',
    view_home: 'Vista padrão', view_front: 'Frente', view_side: 'Lado', view_back: 'Costas', xray: 'Ver por dentro',
    hint: 'Pegue o robô pela cabeça, pelo corpo ou por um braço e mova. Arraste o fundo para girar em volta dele.',
    hint_head: 'Cabeça: para cima e para baixo inclina, para os lados gira o corpo',
    hint_body: 'Corpo: arraste para os lados para girar',
    hint_left: 'Braço esquerdo: para cima e para baixo levanta, para os lados abre',
    hint_right: 'Braço direito: para cima e para baixo levanta, para os lados abre',
    drop: 'Solte aqui uma imagem ou um movimento',
    new_move: 'Novo', play: 'Tocar', stop: 'Parar', record: 'Gravar', recording: 'Parar de gravar',
    add_pose: 'Adicionar pose', delete_pose: 'Apagar pose', loop: 'Repetir', save: 'Salvar',
    delete_move: 'Apagar movimento', export: 'Exportar',
    title: 'Nome do movimento', untitled: 'Novo movimento', recorded: 'Gravação', editing: 'Editando a pose em {t} s',
    empty: 'Mova o robô e clique em “Adicionar pose”. Repita para cada pose do movimento, ou clique em “Gravar” e só mova.',
    saved: 'Salvo: {name}', deleted: 'Apagado: {name}', undo: 'Desfazer', replaced: 'Você estava editando outro movimento.',
    offline: 'O Studio não está rodando', connecting: 'Conectando…', emulated: 'Robô emulado', usb: 'Robô no USB',
    phone: 'Celular', door: 'Deixar outros aparelhos entrarem', door_help: 'Seu celular, ou qualquer aparelho da sua rede, também move o robô. Se o sistema perguntar, permita em redes privadas.',
    door_scan: 'Aponte a câmera do celular, no mesmo Wi-Fi. Ou digite este endereço:',
    door_lock: 'Quem tem este endereço move o robô. Desligar tira todo mundo e troca a chave.',
    shut: 'Sem acesso ao computador',
    robot: 'Robô', use_usb: 'Usar o robô no USB', use_emulated: 'Usar o robô emulado',
    no_robot: 'Sem robô', blocked: 'travada', missing: 'sem resposta',
    blocked_help: 'Alguma coisa impediu esta junta, e ela parou de forçar. Libere e mova de novo.',
    missing_help: 'O servo desta junta não responde: confira o cabo.', fps: '{n} quadros/s', language: 'Idioma', nothing_moved: 'Nada foi gravado',
    modes: 'Modos', react: 'Reagir a você', react_help: 'Olha para a sua mão, acena de volta e sente quando você o levanta ou sacode.',
    noticed: 'Percebeu: {what}', try_it: 'Com o robô emulado, experimente:',
    no_senses: 'O firmware deste robô não diz o que ele sente', no_gestures: 'O sensor de gestos não responde: confira o cabo no peito',
    no_motion: 'O sensor de movimento não responde: confira o cabo no peito',
    camera_n: 'Câmera {n}', camera_demo: 'Sem câmera: demonstração',
    app_mimic: 'Imitar você', mimic_help: 'O robô faz o que você faz, visto pela câmera. A imagem não sai deste computador.',
    starting: 'Iniciando…', models: 'Baixando os modelos (22 MB)…', no_models: 'Não deu para baixar os modelos',
    following: 'Está seguindo você', nobody: 'Não vê ninguém', no_camera: 'A câmera não responde',
    needs: 'Para usar, instale: {command}',
    app_voice: 'Assistente de voz', voice_help: 'Diga “robô” e o que você quer. O que você fala é entendido neste computador.',
    voice_help_claude: 'O que você disser ao robô vai para a Anthropic, como texto. Usa a sua conta, e é pago.',
    voice_help_local: 'O que você fala é entendido neste computador, por um modelo que você baixou (Ollama e afins).',
    brain_offline: 'Comandos, sem internet', brain_local: 'Modelo local (Ollama)', brain_claude: 'Claude (sua conta, pago)',
    app_events: 'Reagir ao PC', events_help: 'Dança com a música, avisa das notificações e dorme quando você sai.',
    source_presence: 'Sua saída', source_music: 'Música', source_notifications: 'Notificações', source_clock: 'Horas',
    source_load: 'PC no limite', source_battery: 'Bateria', watching: 'Está atento', dancing: 'Está dançando', sleeping: 'Dormindo até você voltar', nothing_to_watch: 'Este computador não tem nada disso',
    field_calendar: 'Agenda', calendar_example: 'endereço ou arquivo .ics', no_calendar: 'Não deu para ler a agenda; o resto funciona',
    app_home: 'Home Assistant', home_help: 'Sua casa inteligente vê o robô e manda nele, pelo broker MQTT dela.',
    field_broker: 'Broker', broker_example: 'homeassistant.local', field_user: 'Usuário', user_example: 'se ele pedir', field_password: 'Senha', password_example: '',
    connecting: 'Conectando…', at_home: 'Conectado ao broker', no_broker: 'O broker não responde neste endereço', broker_refused: 'O broker recusou o usuário ou a senha',
    waiting: 'Diga “robô” e o que você quer', attentive: 'Está ouvindo você', voice_models: 'Baixando os modelos (547 MB)…',
    no_microphone: 'Nenhum microfone responde', no_local_model: 'Nenhum modelo local responde: abra o Ollama e baixe um',
    no_claude: 'Instale com “pip install anthropic” e entre com “ant auth login”, ou defina ANTHROPIC_API_KEY',
    alone: 'Sozinho', alone_help: 'O que ele mostra sem o computador, além do próprio rosto: suas imagens, GIFs e vídeos, no cartão microSD da cabeça dele.',
    card_size: 'Cartão de {size}, {free} livres', emulated_card: 'O cartão do robô emulado se esvazia quando ele é fechado',
    no_card: 'Não há cartão na cabeça dele, ou o sistema de arquivos não é FAT32', card_full: 'Não cabe no cartão',
    old_firmware: 'O firmware deste robô não mostra nada de um cartão: precisa ser o 3.1 ou mais novo', no_clips: 'Ainda não há nada no cartão',
    when: 'Quando', now_and_then: 'De vez em quando', clip_file: 'Imagem, GIF ou vídeo…', clip_now: 'O que ele mostra agora',
    preparing: 'Preparando…', sending: 'A caminho do robô: {n} %', kept: 'No cartão: {name}', remove: 'Apagar', sure: 'Apagar mesmo?',
    remove_clip: 'Apagar {name}',
    face: { neutral: 'Neutro', excited: 'Animado', sad: 'Triste', angry: 'Bravo', scared: 'Assustado', disdain: 'Desdém',
      happy: 'Feliz', surprised: 'Surpreso', sleepy: 'Com sono', asleep: 'Dormindo', love: 'Paixão', wink: 'Piscadela',
      curious: 'Curioso', thinking: 'Pensando', listening: 'Ouvindo', suspicious: 'Suspeito', tired: 'Cansado', dizzy: 'Tonto' },
    event: { up: 'Mão para cima', down: 'Mão para baixo', left: 'Mão para a esquerda', right: 'Mão para a direita', near: 'Mão chegando perto',
      away: 'Mão se afastando', clockwise: 'Círculo horário', counterclockwise: 'Círculo anti-horário', wave: 'Aceno',
      picked_up: 'Levantado', put_down: 'Posto na mesa', shaken: 'Sacudido' },
    move: { wave: 'Acenar', yes: 'Sim', no: 'Não', dance: 'Dançar', celebrate: 'Comemorar', hug: 'Abraçar',
      stretch: 'Espreguiçar', 'look-around': 'Olhar em volta', think: 'Pensar', sulk: 'Ficar triste', grumble: 'Resmungar',
      sleep: 'Dormir', bow: 'Reverência', march: 'Marchar' },
  },
};

let words = WORDS.en;
let current = 'en';

export function choose(language) {
  current = language in WORDS ? language : 'en';
  words = WORDS[current];
  document.documentElement.lang = current === 'pt' ? 'pt-BR' : current;
  for (const e of document.querySelectorAll('[data-i18n]')) e.textContent = t(e.dataset.i18n);
  for (const e of document.querySelectorAll('[data-i18n-label]')) {
    e.title = t(e.dataset.i18nLabel);
    e.setAttribute('aria-label', e.title);
  }
  for (const e of document.querySelectorAll('[data-i18n-placeholder]')) e.placeholder = t(e.dataset.i18nPlaceholder);
}

export const language = () => current;

/** The words for `key`, with {name} filled in from `values`. */
export function t(key, values = {}) {
  return (words[key] ?? key).replace(/\{(\w+)\}/g, (_, name) => values[name] ?? '');
}

export const faceName = (name) => words.face[name] ?? name;
export const eventName = (name) => words.event[name] ?? name;
export const moveName = ({ name, title, own }) => (own ? title : words.move[name] ?? title);
