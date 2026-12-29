// Everything from sites and the model goes in as text, never as HTML.
const view = document.getElementById('view');
const newLink = document.querySelector('.new-link');
const LIMITS = 'Bu kişiler yapaydır, gerçek insanların yerini tutmaz. Bulguları kendi gözünle doğrula.';
const COLOURS = {nermin: '#7b3f98', mert: '#0f6f86', elif: '#3f6b1f'};
const OTHER_COLOURS = ['#9a4a00', '#2f56b0', '#a02c5c', '#5b5b1a', '#4b4f9e'];
const SECONDS_PER_STEP = 10.7; // measured in the benchmark with the default model on one Mac
const OUTCOMES = {
  completed: 'Başarı işaretine ulaştı',
  claimed_done: '“Bitti” dedi, işaret çıkmadı',
  gave_up: 'Vazgeçti',
  step_limit: 'Adım hakkı bitti',
  model_error: 'Model cevap vermedi',
  model_stop: 'Model durdu',
  stopped: 'Durduruldu',
};
const STATUSES = {running: 'Sürüyor', done: 'Bitti', stopped: 'Durduruldu', failed: 'Yarıda kaldı'};
const ACTIONS = {
  click: 'Tıkladı', type: 'Yazdı', choose: 'Listeden seçti', scroll_down: 'Aşağı kaydırdı',
  scroll_up: 'Yukarı kaydırdı', back: 'Geri döndü', done: '“Bitti” dedi', give_up: 'Vazgeçti',
  invalid: 'Model kullanılabilir bir cevap vermedi',
};
const DOING = {
  ...ACTIONS, click: 'Şuna tıklıyor', type: 'Şuraya yazıyor', choose: 'Listeden seçiyor',
  scroll_down: 'Aşağı kaydırıyor', scroll_up: 'Yukarı kaydırıyor', back: 'Geri dönüyor',
  done: '“Bitti” diyor', give_up: 'Vazgeçiyor',
};
const SIZES = {laptop: 'Laptop (1280 × 800)', tablet: 'Tablet (820 × 1180)', phone: 'Telefon (390 × 844)'};
let draft = {url: '', task: '', sign: '', model: '', size: 'laptop', personas: ['nermin', 'mert']};
let visit = 0; // grows on every page change, so old timers know to stop

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === 'class') node.className = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key in node && typeof value !== 'string') node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat().filter(c => c !== null && c !== undefined && c !== false));
  return node;
}

async function call(path, body, method = body === undefined ? 'GET' : 'POST') {
  let response;
  try {
    response = await fetch(path, body === undefined ? {method} : {
      method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
    });
  } catch {
    throw new Error('Stuckpoint’e ulaşılamıyor. Terminalde hâlâ çalıştığını kontrol et.');
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || 'Beklenmeyen bir hata oldu. Ayrıntı terminalde yazıyor.');
  return data;
}

const alertBox = text => el('p', {class: 'message', role: 'alert'}, text);
const when = iso => new Date(iso).toLocaleString('tr-TR', {day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit'});

// Older runs only noted the name.
const idOf = person => person.persona_id ?? person.persona.toLowerCase();
const aboutOf = person => person.description ?? {nermin: 'Az görüyor, sabırlı', mert: 'Aceleci öğrenci'}[idOf(person)] ?? '';

function colour(node, id) {
  const sum = [...id].reduce((n, c) => n + c.charCodeAt(0), 0);
  node.style.setProperty('--who', COLOURS[id] ?? OTHER_COLOURS[sum % OTHER_COLOURS.length]);
  return node;
}

function show(...nodes) {
  view.replaceChildren(...nodes.filter(Boolean));
}

// ---- Start page

async function startPage(turn) {
  newLink.hidden = true;
  let setup = {models: [], ollama_running: true}, past = [], people = [], problem = '';
  try {
    [setup, past, people] = await Promise.all([call('api/setup'), call('api/runs'), call('api/personas')]);
    if (!setup.ollama_running && setup.models.some(m => m.provider === 'ollama' && m.selected))
      problem = 'Ollama çalışmıyor. Ollama uygulamasını aç ve sayfayı yenile.';
  } catch (e) {
    problem = e.message;
  }
  if (turn !== visit) return;

  const input = (name, label, hint, node) => {
    node.id = name;
    node.value = draft[name];
    node.setAttribute('aria-describedby', name + '-hint');
    node.addEventListener('input', () => { draft[name] = node.value; });
    return el('div', {class: 'field'}, el('label', {for: name}, label), node, el('small', {id: name + '-hint'}, hint));
  };
  const picker = el('select', {id: 'model'}, setup.models.map((m, i) => el('option', {value: String(i)},
    (m.label ?? m.model) + (m.provider === 'openai' ? ' (OpenAI)' : '') + (m.tested ? '' : ', test edilmedi'))));
  const remembered = setup.models.findIndex(m => m.model === draft.model);
  picker.value = String(remembered >= 0 ? remembered : Math.max(0, setup.models.findIndex(m => m.selected)));
  const where = el('small'), quota = el('small', {role: 'status'}), checked = el('div', {class: 'errors'});
  const who = whoTakesPart(people, () => explainQuota());
  const check = el('button', {class: 'text-button', type: 'button', onclick: async () => {
    const m = setup.models[picker.value];
    check.disabled = true;
    checked.replaceChildren(el('p', {class: 'quiet', role: 'status'}, 'Tek bir küçük istek gönderiliyor'));
    try {
      const {ok, message} = await call('api/connection', {provider: m.provider, model: m.model});
      checked.replaceChildren(el('p', {class: ok ? 'message note' : 'message', role: 'status'}, message));
      setup.models = (await call('api/setup')).models;
      explainQuota();
    } catch (e) {
      checked.replaceChildren(alertBox(e.message));
    }
    check.disabled = false;
  }}, 'Bağlantıyı dene');
  const explainQuota = () => {
    const m = setup.models[picker.value];
    const chosen = people.filter(p => draft.personas.includes(p.id));
    const most = chosen.reduce((n, p) => n + p.step_limit + 1, 0); // one more each for the comment
    quota.hidden = m?.per_day === undefined;
    quota.textContent = m?.per_day === undefined ? '' : `En çok ${most} istek gider. Bugün yaklaşık ${m.left} / ${m.per_day} hakkın kaldı. Bu sayı tahmindir, Google sınırı değiştirebilir.`;
  };
  const explain = () => {
    const m = setup.models[picker.value];
    if (!m) return;
    draft.model = m.model;
    where.className = m.leaves_computer ? 'message' : '';
    where.textContent = m.leaves_computer
      ? (m.provider === 'gemini'
        ? 'Ekran görüntüleri Google’a gider. Ücretsiz katmanda Google bunları ürünlerini geliştirmek için kullanabilir. Yalnızca sahte veri ve paylaşabileceğin siteler kullan.'
          + (m.key ? '' : ' Önce anahtarını gemini-key.txt dosyasına yapıştır.')
        : 'Dikkat: bu modelde ekran görüntüleri bilgisayarından çıkar ve modeli çalıştıran şirkete gider.')
      : 'Ücretsiz. Ekran görüntüleri bilgisayarında kalır.';
    check.hidden = !m.leaves_computer;
    checked.replaceChildren();
    explainQuota();
  };
  picker.addEventListener('change', explain);
  explain();

  const size = el('select', {id: 'size', onchange: () => { draft.size = size.value; }},
    Object.entries(SIZES).map(([value, label]) => el('option', {value}, label)));
  size.value = draft.size;

  const errors = el('div', {class: 'errors'}, problem ? alertBox(problem) : null);
  const button = el('button', {class: 'button', type: 'submit'}, 'Denemeyi başlat');
  const form = el('form', {novalidate: true, onsubmit: async event => {
    event.preventDefault();
    errors.replaceChildren();
    button.disabled = true;
    button.textContent = 'Site kontrol ediliyor';
    const m = setup.models[picker.value] || {provider: 'ollama', model: ''};
    try {
      const {id} = await call('api/runs', {
        url: draft.url, task: draft.task, sign: draft.sign, provider: m.provider, model: m.model, size: draft.size, personas: draft.personas,
      });
      location.hash = '#/run/' + id;
    } catch (e) {
      errors.replaceChildren(alertBox(e.message));
      button.disabled = false;
      button.textContent = 'Denemeyi başlat';
    }
  }},
  input('url', 'Site adresi', 'Yalnızca kendi sitenin ya da denemeye iznin olan bir sitenin adresi.',
    el('input', {type: 'text', inputmode: 'url', placeholder: 'http://localhost:3000', autocomplete: 'off', spellcheck: 'false'})),
  input('task', 'Görev', 'Kişinin sitede yapmasını istediğin tek iş.',
    el('textarea', {rows: '2', placeholder: '1 adet mavi kupa satın al'})),
  input('sign', 'Başarı işareti', 'Yalnızca görev bitince çıkan bir yazı, /tamam gibi bir adres ya da varılacak dış sitenin adresi. Kararı araç buna bakarak verir.',
    el('input', {type: 'text', placeholder: 'Siparişiniz alındı', autocomplete: 'off'})),
  el('div', {class: 'pair'},
    el('div', {class: 'field'}, el('label', {for: 'size'}, 'Ekran'), size),
    el('div', {class: 'field'}, el('label', {for: 'model'}, 'Model'), picker)),
  el('div', {class: 'field'}, where, quota, el('div', {}, check), checked),
  errors, el('div', {}, button));

  show(el('div', {class: 'start'},
    el('section', {}, el('h1', {}, 'Yayınlamadan önce siteni yapay kişiler denesin'), form),
    el('div', {}, who,
    el('section', {class: 'past'}, el('h2', {}, 'Önceki denemeler'),
      past.length ? el('ul', {}, past.map(pastRun))
        : el('p', {class: 'quiet'}, 'Henüz deneme yok. İlk denemeyi başlatınca burada görünür.')))));
}

function whoTakesPart(people, changed) {
  draft.personas = draft.personas.filter(id => people.some(p => p.id === id));
  const estimate = el('p', {class: 'estimate', role: 'status'});
  const update = () => {
    const chosen = people.filter(p => draft.personas.includes(p.id));
    const steps = chosen.reduce((n, p) => n + p.step_limit, 0);
    const minutes = Math.max(1, Math.round((steps + chosen.length) * SECONDS_PER_STEP / 60));
    estimate.textContent = chosen.length
      ? `En çok yaklaşık ${minutes} dakika sürer. Kişiler sırayla çalışır, süre bilgisayara ve modele göre değişir.`
      : 'En az bir kişi seç.';
  };
  const boxes = people.map(p => {
    const box = el('input', {type: 'checkbox', id: 'who-' + p.id, checked: draft.personas.includes(p.id), onchange: () => {
      draft.personas = people.filter(q => q.id === p.id ? box.checked : draft.personas.includes(q.id)).map(q => q.id);
      update();
      changed();
    }, 'aria-describedby': 'about-' + p.id});
    return colour(el('li', {class: 'choice'}, box, el('div', {},
      el('label', {for: 'who-' + p.id, class: 'who'}, p.name),
      el('small', {id: 'about-' + p.id}, describeLimits(p) + (p.tested || !p.builtin ? '' : '. Henüz denenmedi')))), p.id);
  });
  update();
  return el('section', {class: 'who-takes-part'},
    el('div', {class: 'title-row'}, el('h2', {}, 'Kimler denesin?'), el('a', {href: '#/personas'}, 'Kişiler')),
    el('ul', {}, boxes), estimate);
}

const capital = text => text.charAt(0).toLocaleUpperCase('tr') + text.slice(1);
const describeLimits = p => p.limits.length ? capital(p.limits.join(', ')) : 'Aracın uyguladığı bir sınırı yok';

// ---- Personas

const EXPERIENCE = {low: 'Az', medium: 'Orta', high: 'Çok'};
const NEW_PERSONA = {name: '', age: 30, description: '', experience: 'medium', blur: 0, step_limit: 20, size: null};

async function personasPage(turn) {
  newLink.hidden = false;
  let people;
  try {
    people = await call('api/personas');
  } catch (e) {
    if (turn === visit) show(alertBox(e.message));
    return;
  }
  if (turn !== visit) return;
  const editor = el('div', {class: 'editor'});
  const refresh = () => personasPage(turn);
  const edit = (persona, id) => {
    editor.replaceChildren(personaForm(persona, id, refresh, () => editor.replaceChildren()));
    editor.querySelector('input').focus();
  };
  show(el('div', {class: 'title-row people-title'}, el('h1', {}, 'Kişiler'),
    el('button', {class: 'button', type: 'button', onclick: () => edit(NEW_PERSONA)}, 'Yeni kişi')),
  el('p', {class: 'message note'}, 'Kişiyi asıl farklı kılan, aracın uyguladığı sınırdır: bulanıklık, adım hakkı ve ekran boyutu. Yaş ve tanım modele yalnızca yazıyla söylenir, tek başına davranışı pek değiştirmeyebilir.'),
  el('div', {class: 'people'}, el('ul', {}, people.map(p => personaRow(p, edit, refresh))), editor));
}

function personaRow(p, edit, refresh) {
  const errors = el('div', {class: 'errors'});
  const actions = el('div', {class: 'row-actions'});
  const copy = () => {
    const name = `${p.name} kopyası`.slice(0, 30);
    edit({...p, name});
  };
  const usual = () => actions.replaceChildren(
    ...(p.builtin ? [] : [el('button', {class: 'text-button', type: 'button', onclick: () => edit(p, p.id)}, 'Düzenle')]),
    el('button', {class: 'text-button', type: 'button', onclick: copy}, 'Kopyala'),
    ...(p.builtin ? [] : [el('button', {class: 'text-button', type: 'button', onclick: ask}, 'Sil')]));
  const ask = () => {
    actions.replaceChildren(
      el('button', {class: 'text-button danger', type: 'button', onclick: async () => {
        try {
          await call('api/personas/' + p.id, undefined, 'DELETE');
          refresh();
        } catch (e) {
          errors.replaceChildren(alertBox(e.message));
        }
      }}, 'Evet, sil'),
      el('button', {class: 'text-button', type: 'button', onclick: usual}, 'Vazgeç'));
    actions.firstChild.focus();
  };
  usual();
  const notes = [p.builtin ? 'Hazır kişi' : 'Senin kişin', p.builtin && !p.tested ? 'henüz denenmedi' : ''].filter(Boolean);
  return colour(el('li', {class: 'persona'},
    el('div', {}, el('h2', {class: 'who'}, `${p.name}, ${p.age}`), p.description ? el('p', {class: 'break'}, p.description) : null,
      el('p', {}, describeLimits(p)), el('p', {class: 'quiet'}, notes.join(', '))),
    actions, errors), p.id);
}

function blurWords(blur) {
  if (!blur) return 'Bulanıklık yok, ekranı olduğu gibi görür.';
  if (blur < 2) return 'Küçük yazılar zorlaşır, normal yazılar okunur.';
  if (blur <= 3) return 'Küçük ve soluk yazıların çoğu okunmaz, normal yazıların bir kısmı kaçabilir.';
  return 'Normal yazılar da zor okunur. Kişi çoğu sitede takılabilir.';
}

function personaForm(given, id, saved, cancel) {
  const p = {...given};
  const errors = el('div', {class: 'errors'});
  const warning = el('p', {class: 'message', role: 'status'},
    'Bu kişinin aracın uyguladığı bir sınırı yok. Diğer kişilerden pek farklı davranmayabilir. Bulanıklık ekle, adım hakkını azalt ya da küçük bir ekran seç.');
  const sample = el('div', {class: 'sample', 'aria-hidden': 'true'},
    el('strong', {}, 'Sipariş bilgileri'), el('span', {}, 'Teslimat adresini yaz ve devam et.'),
    el('small', {}, 'Mesafeli satış sözleşmesini okudum, onaylıyorum'));
  const blurSaid = el('small', {id: 'p-blur-hint'}), stepsSaid = el('small', {id: 'p-steps-hint'}), sizeSaid = el('small', {id: 'p-size-hint'});
  const update = () => {
    sample.style.filter = p.blur ? `blur(${p.blur}px)` : 'none';
    blurSaid.textContent = `${p.blur.toLocaleString('tr')}: ${blurWords(p.blur)}`;
    stepsSaid.textContent = `${p.step_limit} adım sonra deneme biter. Aceleci biri için az, sabırlı biri için çok ver. 20 ve üstü sınır sayılmaz.`;
    sizeSaid.textContent = p.size ? 'Bu kişi siteyi her zaman bu boyutta görür.' : 'Denemeyi başlatırken seçtiğin ekranı kullanır.';
    warning.hidden = p.blur > 0 || p.step_limit < 20 || ['tablet', 'phone'].includes(p.size);
  };
  const field = (key, label, node, hint, read = v => v) => {
    node.id = 'p-' + key;
    node.value = p[key] ?? '';
    node.addEventListener('input', () => { p[key] = read(node.value); update(); });
    if (hint) node.setAttribute('aria-describedby', hint.id);
    return el('div', {class: 'field'}, el('label', {for: node.id}, label), node, hint);
  };
  const choices = (entries) => el('select', {}, entries.map(([value, label]) => el('option', {value}, label)));
  const number = v => v === '' ? null : Number(v);
  const form = el('form', {novalidate: true, onsubmit: async event => {
    event.preventDefault();
    const {name, age, description, experience, blur, step_limit, size} = p;
    try {
      await call('api/personas' + (id ? '/' + id : ''), {name, age, description, experience, blur, step_limit, size}, id ? 'PUT' : 'POST');
      saved();
    } catch (e) {
      errors.replaceChildren(alertBox(e.message));
    }
  }},
  el('h2', {}, id ? `${given.name}: düzenle` : 'Yeni kişi'),
  el('div', {class: 'pair'},
    field('name', 'Adı', el('input', {type: 'text', maxlength: '30', autocomplete: 'off'})),
    field('age', 'Yaşı', el('input', {type: 'number', min: '5', max: '110'}), null, number)),
  field('description', 'Kısa tanım', el('input', {type: 'text', maxlength: '200', autocomplete: 'off', placeholder: 'Muhasebeci, sabırsız'})),
  field('experience', 'Teknoloji deneyimi', choices(Object.entries(EXPERIENCE))),
  el('h3', {}, 'Aracın uyguladığı sınırlar'),
  field('blur', 'Bulanıklık', el('input', {type: 'range', min: '0', max: '6', step: '0.5'}), blurSaid, Number),
  el('div', {class: 'sample-frame'}, sample),
  field('step_limit', 'Adım hakkı', el('input', {type: 'range', min: '3', max: '30'}), stepsSaid, Number),
  field('size', 'Ekranı', choices([['', 'Denemede seçilen'], ...Object.entries(SIZES)]), sizeSaid, v => v || null),
  warning,
  el('p', {class: 'quiet'}, 'Formlara yazacağı sahte ad, adres ve telefon kendiliğinden hazırlanır.'),
  errors,
  el('div', {class: 'actions'}, el('button', {class: 'button', type: 'submit'}, 'Kaydet'),
    el('button', {class: 'button plain', type: 'button', onclick: cancel}, 'Vazgeç')));
  update();
  return form;
}

function pastRun(run) {
  const people = run.outcomes.filter(o => o.outcome).map(o => `${o.persona}: ${OUTCOMES[o.outcome]}`);
  return el('li', {}, el('a', {href: '#/run/' + run.id},
    el('strong', {}, run.task),
    el('span', {}, run.url),
    el('span', {}, `${when(run.created)}, ${STATUSES[run.status].toLocaleLowerCase('tr')}`),
    people.length ? el('span', {}, people.join('. ')) : null));
}

// ---- One run

const ACTION_SHOWN_MS = 2200; // long enough to see the marker; the model needs longer than that to think
const wait = ms => new Promise(done => setTimeout(done, ms));

async function runPage(id, turn) {
  newLink.hidden = false;
  let last = '', stage = null;
  const shown = {}; // how many steps of each persona the viewer has already seen
  while (turn === visit) {
    let run;
    try {
      run = await call('api/runs/' + id);
    } catch (e) {
      if (turn !== visit) return;
      show(alertBox(e.message));
      return;
    }
    if (turn !== visit) return;
    if (run.status !== 'running') return report(run, turn);
    stage ??= liveFrame(run);
    // Opening the page in the middle of a run starts at the latest action, not at the first.
    for (const p of run.personas) shown[p.persona] ??= Math.max(0, p.steps.length - 1);
    const behind = run.personas.find(p => shown[p.persona] < p.steps.length);
    if (behind) {
      live(run, stage, behind, behind.steps[shown[behind.persona]++]);
      last = '';
      await wait(ACTION_SHOWN_MS);
      continue;
    }
    const now = JSON.stringify(run);
    if (now !== last) live(run, stage, run.personas.at(-1));
    last = now;
    await wait(700);
  }
}

function heading(run, ...actions) {
  return el('div', {class: 'run-head'},
    el('div', {}, el('h1', {}, run.task),
      el('p', {class: 'quiet break'}, `${run.url} adresinde, ${when(run.created)}. Başarı işareti: “${run.sign}”. Model: ${run.model}. Ekran: ${(SIZES[run.size] ?? 'eski boyut').split(' (')[0].toLocaleLowerCase('tr')}`)),
    el('div', {class: 'actions'}, actions));
}

const picture = (run, person, name) => `runs/${run.id}/${idOf(person)}/${name}`;

// The heading and its stop button stay in place; only the returned part is redrawn.
function liveFrame(run) {
  const stop = el('button', {class: 'button stop', type: 'button', onclick: async () => {
    stop.disabled = true;
    stop.textContent = 'Durduruluyor';
    await call(`api/runs/${run.id}/stop`, {}).catch(() => {});
  }}, 'Durdur');
  const stage = el('div');
  show(heading(run, stop), stage);
  return stage;
}

// With `acting`, show that step: the picture it was decided on, marked where the persona acts.
function live(run, stage, person, acting = null) {
  if (!person) {
    stage.replaceChildren(el('p', {class: 'waiting'}, 'Site açılıyor'));
    return;
  }
  const step = acting ?? person.steps.at(-1);
  const steps = acting ? person.steps.slice(0, acting.number) : person.steps;
  const shot = acting?.screenshot ?? person.current?.screenshot ?? 'final.png';
  const number = acting?.number ?? person.current?.number ?? person.steps.length;
  const later = run.names.slice(run.chosen.indexOf(idOf(person)) + 1);
  const next = later.length ? `Sırada: ${later.join(', ')}` : 'Son kişi.';
  const status = acting ? actionLine(acting, DOING)
    : person.outcome !== null ? 'Denemeyi yorumluyor' : 'Ekrana bakıp karar veriyor';
  // Keep the picture that is already there, so the view does not flash.
  const image = el('img', {alt: `${person.persona}, baktığı ekran`, src: picture(run, person, shot)});
  const old = stage.querySelector('.shot img');
  stage.replaceChildren(colour(el('div', {class: 'live'},
    shotFrame(person, old?.src === image.src ? old : image, acting ? marker(acting, 'press now-pressed') : null),
    el('div', {class: 'now'},
      el('div', {}, el('h2', {class: 'who'}, person.persona), el('p', {class: 'quiet'}, aboutOf(person))),
      el('p', {}, `Adım ${number} / ${person.step_limit}`),
      el('p', {class: acting ? 'doing' : 'doing waiting quiet', role: 'status'}, status),
      stuckLine(steps, acting ? steps.length - 1 : -1),
      step ? el('div', {}, el('p', {class: 'quiet'}, acting ? 'Düşüncesi' : 'Son düşüncesi'),
        el('p', {class: 'thought'}, step.thought || ACTIONS[step.kind])) : null,
      el('p', {class: 'queue quiet'}, next))), idOf(person)));
}

const viewport = person => person.viewport ?? [1000, 700]; // older runs did not note it

// Keeps the shape of the persona's window. Tall phone pictures stay within the screen.
function shotFrame(person, ...children) {
  const [w, h] = viewport(person), frame = el('div', {class: 'shot'}, children);
  frame.style.aspectRatio = `${w} / ${h}`;
  frame.style.maxWidth = `calc(72vh * ${w / h})`;
  return frame;
}

// A ring on the picture. The model counts 0 to 1000 across it, so percentages fit any width.
function marker(step, look) {
  const spot = el('span', {class: look});
  spot.hidden = !step || step.x === null || (step.x === 0 && step.y === 0);
  if (step) {
    spot.style.left = step.x / 10 + '%';
    spot.style.top = step.y / 10 + '%';
  }
  return spot;
}

function actionLine(step, words) {
  const r = step.result, label = r?.target?.label;
  const what = step.kind === 'type' ? r?.typed : step.kind === 'choose' ? step.text : '';
  return words[step.kind] + (label ? `: ${label}` : '') + (what ? ` (“${what}”)` : '');
}

// How many times the same spot was pressed with nothing happening, for each step.
function pileUp(steps) {
  const seen = {};
  return steps.map(s => {
    const r = s.result, t = r?.target;
    if (s.kind !== 'click' || !t || r.changed || r.blocked_url || t.editable || t.options.length || r.intent === 'miss' || (t.beside && r.intent !== 'match')) return 0;
    const key = s.url + ' ' + t.key;
    return seen[key] = (seen[key] || 0) + 1;
  });
}

function stuckLine(steps, index, choose) {
  const piles = pileUp(steps);
  return el('div', {class: 'stuck-line', role: 'group', 'aria-label': 'Adımlar'}, steps.map((s, i) => {
    const bar = el('i');
    bar.style.height = 12 + Math.min(piles[i], 12) * 5 + 'px';
    const label = `Adım ${i + 1}: ${ACTIONS[s.kind]}` + (piles[i] ? `, sayfa değişmedi (${piles[i]}. kez)` : '');
    return el('button', {
      type: 'button', class: piles[i] ? 'stuck' : '', 'aria-label': label, title: label,
      disabled: !choose, onclick: () => choose(i), ...(i === index ? {'aria-current': 'step'} : {}),
    }, bar);
  }));
}

function player(run, person) {
  let index = 0;
  const frames = person.steps.length + 1; // the last one is the page the persona left behind
  const image = el('img', {});
  const frame = shotFrame(person, image);
  const count = el('span', {role: 'status'});
  const line = el('div');
  const thought = el('p', {class: 'thought'});
  const back = el('button', {class: 'step', type: 'button', 'aria-label': 'Önceki adım', onclick: () => go(index - 1)}, '‹');
  const next = el('button', {class: 'step', type: 'button', 'aria-label': 'Sonraki adım', onclick: () => go(index + 1)}, '›');
  const piles = pileUp(person.steps);

  function go(to, focusLine = false) {
    index = Math.max(0, Math.min(frames - 1, to));
    const step = person.steps[index];
    image.src = picture(run, person, step ? step.screenshot : 'final.png');
    image.alt = step ? `${person.persona}, ekran, adım ${index + 1}` : `${person.persona}, son ekran`;
    frame.replaceChildren(image, marker(step, piles[index] ? 'press' : 'press fine'));
    count.textContent = step ? `Adım ${index + 1} / ${person.steps.length}` : 'Son ekran';
    thought.replaceChildren(...(step ? describe(step) : [OUTCOMES[person.outcome] + '.']));
    back.disabled = index === 0;
    next.disabled = index === frames - 1;
    line.replaceChildren(stuckLine(person.steps, index, i => go(i, true)));
    if (focusLine) line.querySelector('[aria-current]')?.focus();
  }

  const node = colour(el('section', {class: 'player', 'aria-label': person.persona},
    el('header', {}, el('div', {}, el('h2', {class: 'who'}, person.persona), el('p', {class: 'quiet'}, aboutOf(person))),
      el('strong', {}, OUTCOMES[person.outcome] ?? 'Yarıda kaldı')),
    frame, line,
    el('div', {class: 'controls'}, back, count, next), thought), idOf(person));
  go(0);
  return {
    node, go, frames, get index() { return index; },
    blur(on) {
      // The blur is in pixels of the original picture; scale it to the size shown.
      image.style.filter = on && person.blur ? `blur(${person.blur * image.clientWidth / viewport(person)[0]}px)` : '';
    },
  };
}

function describe(step) {
  const r = step.result;
  const extra = [
    ...(r?.dialogs ?? []).map(d => `Site uyarı gösterdi: “${d}”`),
    r?.blocked_url ? `Bu, dış siteye giden bağlantı (${r.blocked_url}). Araç oraya gitmedi.` : '',
  ].filter(Boolean).join(' ');
  return [el('strong', {}, actionLine(step, ACTIONS)), el('br'), step.thought, extra ? el('br') : '', extra];
}

function report(run, turn) {
  const errors = el('div');
  const again = el('button', {class: 'button', type: 'button', onclick: async () => {
    again.disabled = true;
    errors.replaceChildren();
    try {
      const {id} = await call(`api/runs/${run.id}/repeat`, {});
      location.hash = '#/run/' + id;
    } catch (e) {
      errors.replaceChildren(alertBox(e.message));
      again.disabled = false;
    }
  }}, 'Yeniden çalıştır');
  const people = run.personas.filter(p => p.steps.length);
  const players = people.map(p => player(run, p));
  const status = run.status === 'stopped' ? 'Deneme durduruldu. Buraya kadar olanları görebilirsin.' : run.error;

  let playing = false;
  const play = el('button', {class: 'button plain', type: 'button', onclick: async () => {
    playing = !playing;
    play.textContent = playing ? 'Duraklat' : 'Birlikte oynat';
    if (!playing) return;
    if (players.every(p => p.index === p.frames - 1)) players.forEach(p => p.go(0));
    while (playing && turn === visit && players.some(p => p.index < p.frames - 1)) {
      await new Promise(done => setTimeout(done, 1400));
      if (playing) players.forEach(p => p.go(p.index + 1));
    }
    playing = false;
    play.textContent = 'Birlikte oynat';
  }}, 'Birlikte oynat');
  const blurred = people.some(p => p.blur);
  const eyes = el('input', {type: 'checkbox', onchange: () => players.forEach(p => p.blur(eyes.checked))});

  const findings = people.flatMap((p, i) => p.findings.map(f => finding(run, p, f, players[i])));
  const complete = run.status === 'done';
  show(heading(run, again), errors,
    status ? el('p', {class: 'message note', role: 'status'}, status) : null,
    ...(players.length ? [
      el('div', {class: 'together'}, play,
        blurred ? el('label', {}, eyes, 'Az gören kişinin gördüğü gibi bulanık göster') : null),
      el('div', {class: 'players'}, players.map(p => p.node)),
      el('section', {class: 'findings'}, el('h2', {}, 'Bulgular'),
        el('p', {class: 'quiet'}, findings.length
          ? '“Ölçüldü” yazanları araç kendisi gördü. “Belirsiz” yazanlarda sorunun sitede mi kişide mi olduğu anlaşılmadı. “Kişinin hatası” sitenin sorunu değildir. “Modelin yorumu” yalnızca modelin söylediğidir, yanlış olabilir.'
          : complete ? 'Bu denemede takılma ölçülmedi. Bu, sitede sorun olmadığını kanıtlamaz.' : 'Deneme tamamlanmadığı için bulgu yok.'),
        findings),
    ] : []),
    el('p', {class: 'limits quiet'}, LIMITS));
}

function tagOf(f) {
  if (f.persona_mistake) return el('span', {class: 'tag opinion'}, 'Kişinin hatası');
  return el('span', {class: `tag ${f.label === 'Ölçüldü' ? 'measured' : 'opinion'}`}, f.label);
}

function finding(run, person, f, itsPlayer) {
  const step = person.steps[f.step - 1];
  const spot = el('span', {class: 'press'});
  spot.hidden = !f.spot && !['repeated_click', 'missed_click', 'external_link', 'refilled', 'unseen_answer'].includes(f.kind);
  const [x, y] = f.spot ?? [step?.x ?? 0, step?.y ?? 0];
  spot.style.left = x / 10 + '%';
  spot.style.top = y / 10 + '%';
  const picked = el('button', {class: 'shot', type: 'button', 'aria-label': `${person.persona}: ${f.step}. adımı oynatıcıda göster`, onclick: () => {
    itsPlayer.go(f.step - 1);
    itsPlayer.node.scrollIntoView({block: 'start'});
  }}, el('img', {alt: '', src: picture(run, person, f.screenshot)}), spot);
  const [w, h] = viewport(person);
  picked.style.aspectRatio = `${w} / ${h}`;
  if (h > w) picked.style.maxWidth = '180px';
  const path = f.url.replace(/^https?:\/\/[^/]+/, '') || '/';
  return colour(el('article', {class: 'finding'},
    picked,
    el('div', {},
      el('p', {}, tagOf(f),
        el('strong', {class: 'who'}, person.persona)),
      el('h3', {}, f.message),
      el('dl', {},
        el('dt', {}, 'Yer'), el('dd', {}, (f.place ? `“${f.place}”, ` : '') + `${path}, adım ${f.step}`),
        f.thought ? [el('dt', {}, 'Düşüncesi'), el('dd', {}, f.thought)] : null,
        f.fix ? [el('dt', {}, 'Öneri'), el('dd', {}, f.fix)] : null),
      f.note ? el('p', {class: 'quiet'}, f.note) : null,
      f.comment ? el('div', {class: 'comment'},
        el('p', {}, el('span', {class: 'tag opinion'}, f.comment.label)),
        el('p', {}, f.comment.why),
        f.comment.fix ? el('p', {}, el('span', {class: 'quiet'}, 'Önerisi: '), f.comment.fix) : null,
        f.comment.note ? el('p', {class: 'quiet'}, f.comment.note) : null) : null)), idOf(person));
}

// ---- Pages

function open() {
  const turn = ++visit;
  const run = location.hash.match(/^#\/run\/([\w-]+)$/);
  scrollTo(0, 0);
  if (location.hash === '#/personas') personasPage(turn);
  else run ? runPage(run[1], turn) : startPage(turn);
}
addEventListener('hashchange', open);
open();
