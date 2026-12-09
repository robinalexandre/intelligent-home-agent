// Loaded first by the remote browser's page (compose/browser/browser-viewer.sh): makes it
// usable from a phone. Nothing typed here is kept: no storage, no console, the field is
// emptied as soon as its text is sent.
(function () {
  'use strict';

  var KEY = { tab: 0xff09, enter: 0xff0d, backspace: 0xff08, ctrl: 0xffe3, minus: 0x2d, equal: 0x3d, zero: 0x30 };

  // The helper's words, in the language of the phone's browser; English otherwise.
  var WORDS = {
    en: {
      open: '⌨︎ Type / paste', placeholder: 'Paste or type here', send: 'Send', hide: 'Hide',
      enter: 'Enter', erase: 'Delete', note: "Tap the site's field first, then send.",
      sent: "Sent to the site's field.", offline: 'Not connected yet, try again.'
    },
    fr: {
      open: '⌨︎ Saisir / coller', placeholder: 'Coller ou saisir ici', send: 'Envoyer',
      hide: 'Masquer', enter: 'Entrée', erase: 'Effacer',
      note: "Touchez d'abord le champ du site, puis envoyez.",
      sent: 'Envoyé dans le champ du site.', offline: 'Pas encore connecté, réessayez.'
    },
    es: {
      open: '⌨︎ Escribir / pegar', placeholder: 'Pega o escribe aquí', send: 'Enviar',
      hide: 'Ocultar', enter: 'Intro', erase: 'Borrar',
      note: 'Toca primero el campo del sitio y luego envía.',
      sent: 'Enviado al campo del sitio.', offline: 'Aún no hay conexión, vuelve a intentarlo.'
    },
    zh: {
      open: '⌨︎ 输入 / 粘贴', placeholder: '在此粘贴或输入', send: '发送',
      hide: '隐藏', enter: '回车', erase: '删除',
      note: '先点一下网站的输入框，再发送。',
      sent: '已发送到网站的输入框。', offline: '还没有连上，请重试。'
    }
  };
  var lang = (navigator.language || 'en').slice(0, 2).toLowerCase();
  var T = WORDS[lang] || WORDS.en;

  var ua = navigator.userAgent || '';
  var isIOS = /iPad|iPhone|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);

  // On iOS the stream goes to a <video> fed by a worker, and WebKit (an app's in-app
  // browser above all) refuses to start it without a tap: a black screen with a play
  // button. Drawn on a canvas instead, it starts by itself.
  if (isIOS) {
    var params = new URLSearchParams(window.location.search);
    if (!params.has('offscreen_worker')) {
      params.set('offscreen_worker', 'false');
      window.history.replaceState(null, '', window.location.pathname + '?' + params + window.location.hash);
    }
  }

  function send(message) {
    var transport = window.selkiesTransport;
    if (!transport || transport.readyState !== 1) return false;
    transport.send(message);
    return true;
  }

  function press(keysym, withCtrl) {
    if (withCtrl && !send('kd,' + KEY.ctrl)) return false;
    var sent = send('kd,' + keysym) && send('ku,' + keysym);
    if (withCtrl) send('ku,' + KEY.ctrl);
    return sent;
  }

  // Typed as keystrokes into the remote page's focused field, never through the remote
  // clipboard, where it would stay.
  function typeText(text) {
    text = text.replace(/[\r\n]+/g, '');
    return text !== '' && send('co,end,' + text);
  }

  // A stream that still waits for a tap starts on the first one.
  function playPaused() {
    var videos = document.querySelectorAll('video');
    for (var i = 0; i < videos.length; i++) {
      if (videos[i].paused) {
        var playing = videos[i].play();
        if (playing && playing.catch) playing.catch(function () {});
      }
    }
  }

  var STYLE =
    '#agent-input{position:fixed;top:0;left:50%;transform:translateX(-50%);z-index:2147483647;' +
    'font:15px -apple-system,system-ui,sans-serif;color:#fff;max-width:100vw;box-sizing:border-box}' +
    '#agent-input button{font:inherit;color:#fff;background:#2b2b2b;border:1px solid #555;' +
    'border-radius:8px;padding:6px 8px;margin:1px;touch-action:manipulation}' +
    '#agent-input .agent-open{border-top:0;border-radius:0 0 10px 10px;background:rgba(30,30,30,.85)}' +
    '#agent-input .agent-panel{display:none;background:rgba(20,20,20,.95);padding:6px;' +
    'border-radius:0 0 12px 12px;width:min(420px,100vw);box-sizing:border-box}' +
    '#agent-input.agent-expanded .agent-panel{display:block}' +
    '#agent-input.agent-expanded .agent-open{display:none}' +
    '#agent-input .agent-row{display:flex;flex-wrap:wrap;align-items:center;gap:2px}' +
    '#agent-input input[type=text],#agent-input input[type=password]{flex:1;min-width:0;' +
    'font-size:16px;padding:7px;border-radius:8px;border:1px solid #666;background:#fff;color:#000}' +
    '#agent-input label{display:flex;align-items:center;gap:4px;margin:0 4px}' +
    '#agent-input .agent-note{font-size:12px;color:#bbb;margin:2px 4px}';

  function element(tag, attributes, text) {
    var el = document.createElement(tag);
    for (var name in attributes) el.setAttribute(name, attributes[name]);
    if (text) el.textContent = text;
    return el;
  }

  function build() {
    var style = document.createElement('style');
    style.textContent = STYLE;
    document.head.appendChild(style);

    var root = element('div', { id: 'agent-input' });
    // Selkies leaves the keys of this class to the page instead of sending them.
    root.className = 'allow-native-input';
    var open = element('button', { type: 'button', class: 'agent-open' }, T.open);
    var panel = element('div', { class: 'agent-panel' });
    var first = element('div', { class: 'agent-row' });
    var field = element('input', {
      id: 'agent-text', type: 'text', autocomplete: 'username', autocapitalize: 'off',
      autocorrect: 'off', spellcheck: 'false', enterkeyhint: 'send', placeholder: T.placeholder
    });
    first.appendChild(field);
    first.appendChild(element('button', { type: 'button', 'data-action': 'send' }, T.send));
    var second = element('div', { class: 'agent-row' });
    var label = element('label');
    var hidden = element('input', { id: 'agent-hidden', type: 'checkbox' });
    label.appendChild(hidden);
    label.appendChild(document.createTextNode(' ' + T.hide));
    second.appendChild(label);
    second.appendChild(element('button', { type: 'button', 'data-key': 'tab' }, '⇥ Tab'));
    second.appendChild(element('button', { type: 'button', 'data-key': 'enter', 'aria-label': T.enter }, '⏎'));
    second.appendChild(element('button', { type: 'button', 'data-key': 'backspace', 'aria-label': T.erase }, '⌫'));
    second.appendChild(element('button', { type: 'button', 'data-zoom': 'minus' }, 'A−'));
    second.appendChild(element('button', { type: 'button', 'data-zoom': 'equal' }, 'A+'));
    second.appendChild(element('button', { type: 'button', 'data-action': 'close' }, '✕'));
    var note = element('div', { class: 'agent-note', id: 'agent-note' }, T.note);
    panel.appendChild(first);
    panel.appendChild(second);
    panel.appendChild(note);
    root.appendChild(open);
    root.appendChild(panel);
    document.body.appendChild(root);

    function submit() {
      if (field.value === '') return;
      note.textContent = typeText(field.value) ? T.sent : T.offline;
      field.value = '';
    }

    hidden.addEventListener('change', function () {
      field.value = '';
      field.type = hidden.checked ? 'password' : 'text';
      field.autocomplete = hidden.checked ? 'current-password' : 'username';
    });
    field.addEventListener('keydown', function (event) {
      if (event.key === 'Enter') {
        event.preventDefault();
        submit();
      }
    });
    root.addEventListener('click', function (event) {
      var button = event.target.closest('button');
      if (!button) return;
      if (button.classList.contains('agent-open')) {
        root.classList.add('agent-expanded');
      } else if (button.dataset.action === 'close') {
        field.value = '';
        root.classList.remove('agent-expanded');
      } else if (button.dataset.action === 'send') {
        submit();
      } else if (button.dataset.key) {
        press(KEY[button.dataset.key], false);
      } else if (button.dataset.zoom) {
        press(KEY[button.dataset.zoom], true);
      }
    });
    window.addEventListener('pagehide', function () {
      field.value = '';
    });
  }

  document.addEventListener('touchend', playPaused, { capture: true, once: true });
  document.addEventListener('click', playPaused, { capture: true, once: true });
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', build);
  } else {
    build();
  }
})();
