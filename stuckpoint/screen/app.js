// Everything from sites and the model goes in as text, never as HTML.
const view = document.getElementById('view');
const newLink = document.querySelector('.new-link');
// In a downloaded report the run and its pictures are inside the page, and there is no server (see export.py).
const saved = JSON.parse(document.getElementById('saved-report')?.textContent ?? 'null');
const LIMITS = 'These personas are synthetic and do not replace real people. Check the findings yourself.';
const COLOURS = {nermin: '#7b3f98', mert: '#0f6f86', elif: '#3f6b1f', deniz: '#8a4b12'};
const OTHER_COLOURS = ['#9a4a00', '#2f56b0', '#a02c5c', '#5b5b1a', '#4b4f9e'];
const SECONDS_PER_STEP = 10.7; // measured in the benchmark with the default model on one Mac
const OUTCOMES = {
  completed: 'Reached the success sign',
  claimed_done: 'Said “done”, but the sign never appeared',
  gave_up: 'Gave up',
  step_limit: 'Ran out of steps',
  model_error: 'The model did not answer',
  model_stop: 'The model stopped',
  stopped: 'Stopped',
};
const SHORT_OUTCOMES = {
  completed: 'Reached it', claimed_done: 'Wrong “done”', gave_up: 'Gave up', step_limit: 'Out of steps',
  model_error: 'No answer', model_stop: 'Model stopped', stopped: 'Stopped',
};
const CUT_OFF = ['stopped', 'model_error', 'model_stop']; // not counted as a try, same as in repeats.py
const STATUSES = {running: 'Running', done: 'Finished', stopped: 'Stopped', failed: 'Cut off'};
const ACTIONS = {
  click: 'Clicked', type: 'Typed', choose: 'Chose from a list', scroll_down: 'Scrolled down',
  scroll_up: 'Scrolled up', back: 'Went back', done: 'Said “done”', give_up: 'Gave up',
  invalid: 'The model gave no usable answer',
};
const DOING = {
  ...ACTIONS, click: 'Clicking', type: 'Typing', choose: 'Choosing from a list',
  scroll_down: 'Scrolling down', scroll_up: 'Scrolling up', back: 'Going back',
  done: 'Saying “done”', give_up: 'Giving up',
};
const SIZES = {laptop: 'Laptop (1280 × 800)', tablet: 'Tablet (820 × 1180)', phone: 'Phone (390 × 844)'};
let draft = {url: '', task: '', sign: '', provider: '', model: '', size: 'laptop', personas: ['nermin', 'mert'], tries: 1};
const MOST_TRIES = 5; // same as in runs.py
let testNext = false; // a model was just added, so try it once the start page is there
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
    throw new Error('Stuckpoint cannot be reached. Check that it is still running in the terminal.');
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || 'Something unexpected went wrong. The terminal shows the details.');
  return data;
}

const alertBox = text => el('p', {class: 'message', role: 'alert'}, text);
const when = iso => new Date(iso).toLocaleString('en-GB', {day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit'});

// Older runs only noted the name.
const idOf = person => person.persona_id ?? person.persona.toLowerCase();
const folderOf = person => person.folder ?? idOf(person); // where the pictures of this try are
const plural = (n, word, more = word + 's') => `${n} ${n === 1 ? word : more}`;
const reached = (completed, tries) => `Reached the success sign in ${completed} of ${plural(tries, 'try', 'tries')}`;
const aboutOf = person => person.description ?? {nermin: 'Low vision, patient', mert: 'Student in a hurry'}[idOf(person)] ?? '';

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
  let setup = {models: [], providers: [], ollama_running: true}, past = [], people = [], problem = '';
  try {
    [setup, past, people] = await Promise.all([call('api/setup'), call('api/runs'), call('api/personas')]);
    if (!setup.ollama_running && setup.models.some(m => m.provider === 'ollama' && m.selected))
      problem = 'Ollama is not running. Open the Ollama app and reload this page, or press “Use another model”.';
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
  const nameOf = m => m.provider === 'custom' ? m.address : setup.providers.find(p => p.id === m.provider)?.name ?? m.provider;
  const providerNote = m => ['ollama', 'gemini'].includes(m.provider) ? '' : ` (${nameOf(m)})`;
  const picker = el('select', {id: 'model'}, setup.models.map((m, i) => el('option', {value: String(i)},
    (m.label ?? m.model) + providerNote(m) + (m.tested ? '' : ', not tested'))));
  const remembered = setup.models.findIndex(m => m.model === draft.model && m.provider === draft.provider);
  picker.value = String(remembered >= 0 ? remembered : Math.max(0, setup.models.findIndex(m => m.selected)));
  const where = el('small'), quota = el('small', {role: 'status'}), checked = el('div', {class: 'errors'});
  const who = whoTakesPart(people, () => explainQuota());
  const check = el('button', {class: 'text-button', type: 'button', onclick: async () => {
    const m = setup.models[picker.value];
    check.disabled = true;
    checked.replaceChildren(el('p', {class: 'quiet', role: 'status'}, 'Sending one small request'));
    try {
      const {ok, message} = await call('api/connection', {provider: m.provider, model: m.model});
      checked.replaceChildren(el('p', {class: ok ? 'message note' : 'message', role: 'status'}, message));
      setup.models = (await call('api/setup')).models;
      explainQuota();
    } catch (e) {
      checked.replaceChildren(alertBox(e.message));
    }
    check.disabled = false;
  }}, 'Test the connection');
  const another = el('button', {class: 'text-button', type: 'button', onclick: () => {
    addModel(setup.providers, setup.models[picker.value], added => {
      Object.assign(draft, added);
      testNext = true;
      if (turn === visit) startPage(turn);
    });
  }}, 'Use another model');
  const remove = el('button', {class: 'text-button', type: 'button', onclick: async () => {
    const m = setup.models[picker.value];
    try {
      await call('api/models/remove', {provider: m.provider, model: m.model});
      draft.model = '';
      if (turn === visit) startPage(turn);
    } catch (e) {
      checked.replaceChildren(alertBox(e.message));
    }
  }}, 'Remove this model');
  const explainQuota = () => {
    const m = setup.models[picker.value];
    const chosen = people.filter(p => draft.personas.includes(p.id));
    const most = draft.tries * chosen.reduce((n, p) => n + p.step_limit + 1, 0); // one more each for the comment
    const sends = `Sends ${most} requests at most${draft.tries > 1 ? `, for ${draft.tries} tries each` : ''}.`;
    quota.hidden = !m?.leaves_computer;
    quota.textContent = !m?.leaves_computer ? '' : m.per_day === undefined ? `${sends} They may cost you money.` : `${sends} About ${m.left} of ${m.per_day} are left today. That is an estimate, and Google can change the limit.`
      + (most > m.left ? ' This run may not finish today.' : '');
    quota.className = most > m?.left ? 'message' : '';
  };
  const explain = () => {
    const m = setup.models[picker.value];
    if (!m) return;
    draft.model = m.model;
    draft.provider = m.provider;
    where.className = m.leaves_computer ? 'message' : '';
    where.textContent = m.leaves_computer
      ? (m.provider === 'gemini'
        ? 'Screenshots go to Google. On the free tier Google may use them to improve its products. Use only made-up data and sites you may share.'
          + (m.key ? '' : ` First add your key under “Use another model”, or paste it into ${setup.key_file}.`)
        : `Screenshots leave your computer and go to ${m.provider === 'custom' ? m.address : m.company ?? 'the company that runs this model'}. Use only made-up data and sites you may share.`)
      : 'Free. Screenshots stay on your computer.';
    check.hidden = !m.testable;
    remove.hidden = !m.saved;
    checked.replaceChildren();
    explainQuota();
  };
  picker.addEventListener('change', explain);
  explain();

  const size = el('select', {id: 'size', onchange: () => { draft.size = size.value; }},
    Object.entries(SIZES).map(([value, label]) => el('option', {value}, label)));
  size.value = draft.size;

  const errors = el('div', {class: 'errors'}, problem ? alertBox(problem) : null);
  const button = el('button', {class: 'button', type: 'submit'}, 'Start the run');
  const form = el('form', {novalidate: true, onsubmit: async event => {
    event.preventDefault();
    errors.replaceChildren();
    button.disabled = true;
    button.textContent = 'Checking the site';
    const m = setup.models[picker.value] || {provider: 'ollama', model: ''};
    try {
      const {id} = await call('api/runs', {
        url: draft.url, task: draft.task, sign: draft.sign, provider: m.provider, model: m.model, size: draft.size, personas: draft.personas, tries: draft.tries,
      });
      location.hash = '#/run/' + id;
    } catch (e) {
      errors.replaceChildren(alertBox(e.message));
      button.disabled = false;
      button.textContent = 'Start the run';
    }
  }},
  input('url', 'Site address', 'Only your own site, or one you have permission to test.',
    el('input', {type: 'text', inputmode: 'url', placeholder: 'http://localhost:3000', autocomplete: 'off', spellcheck: 'false'})),
  input('task', 'Task', 'The one thing the persona should do on the site.',
    el('textarea', {rows: '2', placeholder: 'Buy 1 blue mug'})),
  input('sign', 'Success sign', 'A text that appears only when the task is done, an address such as /done, or the address of the other site it should lead to. The tool decides by this.',
    el('input', {type: 'text', placeholder: 'Your order is placed', autocomplete: 'off'})),
  el('div', {class: 'pair'},
    el('div', {class: 'field'}, el('label', {for: 'size'}, 'Screen'), size),
    el('div', {class: 'field'}, el('div', {class: 'title-row'}, el('label', {for: 'model'}, 'Model'), another), picker)),
  el('div', {class: 'field'}, where, quota, el('div', {class: 'model-actions'}, check, remove), checked),
  errors, el('div', {}, button));

  show(el('div', {class: 'start'},
    el('section', {}, el('h1', {}, 'Let synthetic personas try your site before you publish'), form),
    el('div', {}, who,
    el('section', {class: 'past'}, el('h2', {}, 'Earlier runs'),
      past.length ? el('ul', {}, past.map(pastRun))
        : el('p', {class: 'quiet'}, 'No runs yet. Your first one will appear here.')))));
  if (testNext) {
    testNext = false;
    check.click();
  }
}

// Asks for a provider, a model and a key. The key goes to the local server and is not kept in the page.
function addModel(providers, now, added) {
  const errors = el('div', {class: 'errors'});
  const provider = el('select', {id: 'm-provider'}, providers.map(p => el('option', {value: p.id}, p.name)));
  const address = el('input', {id: 'm-address', type: 'text', inputmode: 'url', placeholder: 'http://localhost:1234/v1', autocomplete: 'off', spellcheck: 'false', 'aria-describedby': 'm-address-hint'});
  const model = el('input', {id: 'm-model', type: 'text', list: 'm-models', autocomplete: 'off', spellcheck: 'false', 'aria-describedby': 'm-model-hint'});
  const key = el('input', {id: 'm-key', type: 'password', autocomplete: 'off', spellcheck: 'false', 'aria-describedby': 'm-key-hint'});
  const known = el('datalist', {id: 'm-models'});
  const keySaid = el('small', {id: 'm-key-hint'}), sent = el('p', {class: 'quiet'});
  const addressField = el('div', {class: 'field'}, el('label', {for: 'm-address'}, 'Address'), address,
    el('small', {id: 'm-address-hint'}, 'Any server that takes the same requests as OpenAI’s chat completions, such as LM Studio or vLLM on your computer, or another company.'));
  const chosen = () => providers.find(p => p.id === provider.value);
  const update = () => {
    const p = chosen(), own = p.id === 'custom';
    addressField.hidden = !own;
    model.placeholder = p.models[0] ?? '';
    known.replaceChildren(...p.models.map(name => el('option', {value: name})));
    keySaid.replaceChildren(...(own ? ['Leave it empty if the server needs none.']
      : p.has_key ? ['A key is saved already. Leave this empty to keep it.']
        : [el('a', {href: p.key_page, target: '_blank', rel: 'noreferrer'}, `Get a key from ${p.name}`)]));
    sent.textContent = `The key is kept in a file on this computer and sent only to ${own ? 'this address' : p.name}. It never appears in a report. Saving also sends one small test request${own ? '' : ', which may cost a little'}.`;
  };
  provider.addEventListener('change', () => { model.value = key.value = ''; update(); });
  if (providers.some(p => p.id === now?.provider)) provider.value = now.provider;
  update();
  const save = el('button', {class: 'button', type: 'submit'}, 'Save and test');
  const dialog = el('dialog', {'aria-labelledby': 'm-title', onclose: () => dialog.remove()},
    el('form', {novalidate: true, onsubmit: async event => {
      event.preventDefault();
      errors.replaceChildren();
      save.disabled = true;
      try {
        const saved = await call('api/models', {provider: provider.value, model: model.value, address: address.value, key: key.value});
        dialog.close();
        added(saved);
      } catch (e) {
        errors.replaceChildren(alertBox(e.message));
        save.disabled = false;
      }
    }},
    el('h2', {id: 'm-title'}, 'Use another model'),
    el('div', {class: 'field'}, el('label', {for: 'm-provider'}, 'Provider'), provider),
    addressField,
    el('div', {class: 'field'}, el('label', {for: 'm-model'}, 'Model name'), model, known,
      el('small', {id: 'm-model-hint'}, 'Written as the provider writes it. It has to read pictures and support structured outputs.')),
    el('div', {class: 'field'}, el('label', {for: 'm-key'}, 'API key'), key, keySaid),
    sent, errors,
    el('div', {class: 'actions'}, save, el('button', {class: 'button plain', type: 'button', onclick: () => dialog.close()}, 'Cancel'))));
  view.append(dialog);
  dialog.showModal();
}

function whoTakesPart(people, changed) {
  draft.personas = draft.personas.filter(id => people.some(p => p.id === id));
  const estimate = el('p', {class: 'estimate', role: 'status'});
  const update = () => {
    const chosen = people.filter(p => draft.personas.includes(p.id));
    const steps = chosen.reduce((n, p) => n + p.step_limit, 0);
    const minutes = Math.max(1, Math.round(draft.tries * (steps + chosen.length) * SECONDS_PER_STEP / 60));
    estimate.textContent = chosen.length
      ? `Takes about ${plural(minutes, 'minute')} at most. Personas go one after another, and the time depends on the computer and the model.`
      : 'Choose at least one persona.';
  };
  const boxes = people.map(p => {
    const box = el('input', {type: 'checkbox', id: 'who-' + p.id, checked: draft.personas.includes(p.id), onchange: () => {
      draft.personas = people.filter(q => q.id === p.id ? box.checked : draft.personas.includes(q.id)).map(q => q.id);
      update();
      changed();
    }, 'aria-describedby': 'about-' + p.id});
    return colour(el('li', {class: 'choice'}, box, el('div', {},
      el('label', {for: 'who-' + p.id, class: 'who'}, p.name),
      el('small', {id: 'about-' + p.id}, describeLimits(p) + (p.tested || !p.builtin ? '' : '. Not tried yet')))), p.id);
  });
  const tries = el('select', {id: 'tries', 'aria-describedby': 'tries-hint', onchange: () => {
    draft.tries = Number(tries.value);
    update();
    changed();
  }}, Array.from({length: MOST_TRIES}, (_, i) => el('option', {value: String(i + 1)}, i ? `${i + 1} times` : 'Once')));
  tries.value = String(draft.tries);
  update();
  return el('section', {class: 'who-takes-part'},
    el('div', {class: 'title-row'}, el('h2', {}, 'Who should try it?'), el('a', {href: '#/personas'}, 'Personas')),
    el('ul', {}, boxes),
    el('div', {class: 'field tries'}, el('label', {for: 'tries'}, 'How often should each one try?'), tries,
      el('small', {id: 'tries-hint'}, 'A persona rarely does the same thing twice. Several tries show how often a problem comes up, and cost that much more time and requests.')),
    estimate);
}

const capital = text => text.charAt(0).toUpperCase() + text.slice(1);
const describeLimits = p => p.limits.length ? capital(p.limits.join(', ')) : 'No limit that the tool enforces';

// ---- Personas

const EXPERIENCE = {low: 'Low', medium: 'Medium', high: 'High'};
const NEW_PERSONA = {name: '', age: 30, description: '', experience: 'medium', blur: 0, step_limit: 20, size: null, mouse: true};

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
  show(el('div', {class: 'title-row people-title'}, el('h1', {}, 'Personas'),
    el('button', {class: 'button', type: 'button', onclick: () => edit(NEW_PERSONA)}, 'New persona')),
  el('p', {class: 'message note'}, 'What really sets a persona apart is the limit that the tool enforces: blur, number of steps, screen size and having no mouse. Age and description are only told to the model and may change little by themselves.'),
  el('div', {class: 'people'}, el('ul', {}, people.map(p => personaRow(p, edit, refresh))), editor));
}

function personaRow(p, edit, refresh) {
  const errors = el('div', {class: 'errors'});
  const actions = el('div', {class: 'row-actions'});
  const copy = () => {
    const name = `${p.name} copy`.slice(0, 30);
    edit({...p, name});
  };
  const usual = () => actions.replaceChildren(
    ...(p.builtin ? [] : [el('button', {class: 'text-button', type: 'button', onclick: () => edit(p, p.id)}, 'Edit')]),
    el('button', {class: 'text-button', type: 'button', onclick: copy}, 'Copy'),
    ...(p.builtin ? [] : [el('button', {class: 'text-button', type: 'button', onclick: ask}, 'Delete')]));
  const ask = () => {
    actions.replaceChildren(
      el('button', {class: 'text-button danger', type: 'button', onclick: async () => {
        try {
          await call('api/personas/' + p.id, undefined, 'DELETE');
          refresh();
        } catch (e) {
          errors.replaceChildren(alertBox(e.message));
        }
      }}, 'Yes, delete'),
      el('button', {class: 'text-button', type: 'button', onclick: usual}, 'Cancel'));
    actions.firstChild.focus();
  };
  usual();
  const notes = [p.builtin ? 'Built in' : 'Yours', p.builtin && !p.tested ? 'not tried yet' : ''].filter(Boolean);
  return colour(el('li', {class: 'persona'},
    el('div', {}, el('h2', {class: 'who'}, `${p.name}, ${p.age}`), p.description ? el('p', {class: 'break'}, p.description) : null,
      el('p', {}, describeLimits(p)), el('p', {class: 'quiet'}, notes.join(', '))),
    actions, errors), p.id);
}

function blurWords(blur) {
  if (!blur) return 'No blur, sees the screen as it is.';
  if (blur < 2) return 'Small text gets hard, normal text can be read.';
  if (blur <= 3) return 'Most small and pale text cannot be read, and some normal text may be missed.';
  return 'Normal text is hard to read too. The persona may get stuck on most sites.';
}

function personaForm(given, id, saved, cancel) {
  const p = {...given};
  const errors = el('div', {class: 'errors'});
  const warning = el('p', {class: 'message', role: 'status'},
    'This persona has no limit that the tool enforces, so it may behave much like the others. Add blur, lower the step limit, choose a small screen or take away the mouse.');
  const sample = el('div', {class: 'sample', 'aria-hidden': 'true'},
    el('strong', {}, 'Order details'), el('span', {}, 'Enter your delivery address and continue.'),
    el('small', {}, 'I have read and accept the terms of sale'));
  const blurSaid = el('small', {id: 'p-blur-hint'}), stepsSaid = el('small', {id: 'p-steps-hint'}), sizeSaid = el('small', {id: 'p-size-hint'});
  const mouseSaid = el('small', {id: 'p-mouse-hint'});
  const update = () => {
    sample.style.filter = p.blur ? `blur(${p.blur}px)` : 'none';
    blurSaid.textContent = `${p.blur}: ${blurWords(p.blur)}`;
    stepsSaid.textContent = `The run ends after ${p.step_limit} steps. Give few to someone in a hurry, many to someone patient. 20 or more does not count as a limit.`;
    sizeSaid.textContent = p.size ? 'This persona always sees the site at this size.' : 'Uses the screen you choose when you start a run.';
    mouseSaid.textContent = p.mouse ? 'Points and clicks wherever it wants.' : 'Gets only where the Tab and arrow keys lead. Finds what cannot be used without a mouse.';
    warning.hidden = !p.mouse || p.blur > 0 || p.step_limit < 20 || ['tablet', 'phone'].includes(p.size);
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
    const {name, age, description, experience, blur, step_limit, size, mouse} = p;
    try {
      await call('api/personas' + (id ? '/' + id : ''), {name, age, description, experience, blur, step_limit, size, mouse}, id ? 'PUT' : 'POST');
      saved();
    } catch (e) {
      errors.replaceChildren(alertBox(e.message));
    }
  }},
  el('h2', {}, id ? `Edit ${given.name}` : 'New persona'),
  el('div', {class: 'pair'},
    field('name', 'Name', el('input', {type: 'text', maxlength: '30', autocomplete: 'off'})),
    field('age', 'Age', el('input', {type: 'number', min: '5', max: '110'}), null, number)),
  field('description', 'Short description', el('input', {type: 'text', maxlength: '200', autocomplete: 'off', placeholder: 'Accountant, impatient'})),
  field('experience', 'Experience with technology', choices(Object.entries(EXPERIENCE))),
  el('h3', {}, 'Limits the tool enforces'),
  field('blur', 'Blur', el('input', {type: 'range', min: '0', max: '6', step: '0.5'}), blurSaid, Number),
  el('div', {class: 'sample-frame'}, sample),
  field('step_limit', 'Step limit', el('input', {type: 'range', min: '3', max: '30'}), stepsSaid, Number),
  field('size', 'Screen', choices([['', 'Chosen for the run'], ...Object.entries(SIZES)]), sizeSaid, v => v || null),
  field('mouse', 'How it gets around', choices([['true', 'Mouse and keyboard'], ['false', 'Keyboard only']]), mouseSaid, v => v === 'true'),
  warning,
  el('p', {class: 'quiet'}, 'The made-up name, address and phone number for forms are created automatically.'),
  errors,
  el('div', {class: 'actions'}, el('button', {class: 'button', type: 'submit'}, 'Save'),
    el('button', {class: 'button plain', type: 'button', onclick: cancel}, 'Cancel')));
  update();
  return form;
}

function pastRun(run) {
  const ended = run.outcomes.filter(o => o.outcome), names = [...new Set(ended.map(o => o.persona))];
  const people = names.map(name => {
    const own = ended.filter(o => o.persona === name).map(o => o.outcome);
    const counted = own.filter(o => !CUT_OFF.includes(o));
    return `${name}: ` + (own.length > 1 && counted.length ? reached(counted.filter(o => o === 'completed').length, counted.length) : OUTCOMES[own[0]]);
  });
  return el('li', {}, el('a', {href: '#/run/' + run.id},
    el('strong', {}, run.task),
    el('span', {}, run.url),
    el('span', {}, `${when(run.created)}, ${STATUSES[run.status].toLowerCase()}`),
    people.length ? el('span', {}, people.join('. ')) : null));
}

// ---- One run

const ACTION_SHOWN_MS = 2200; // long enough to see the marker; the model needs longer than that to think
const wait = ms => new Promise(done => setTimeout(done, ms));

async function runPage(id, turn) {
  newLink.hidden = false;
  let last = '', stage = null;
  const shown = {}; // how many steps of each try the viewer has already seen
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
    for (const p of run.personas) shown[folderOf(p)] ??= Math.max(0, p.steps.length - 1);
    const behind = run.personas.find(p => shown[folderOf(p)] < p.steps.length);
    if (behind) {
      live(run, stage, behind, behind.steps[shown[folderOf(behind)]++]);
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
      el('p', {class: 'quiet break'}, `${run.url}, ${when(run.created)}. Success sign: “${run.sign}”. Model: ${run.model}. Screen: ${(SIZES[run.size] ?? 'older size').split(' (')[0].toLowerCase()}`
        + (run.tries > 1 ? `. ${run.tries} tries each` : ''))),
    el('div', {class: 'actions'}, actions));
}

const source = path => saved ? saved.images[saved.pictures[path]] ?? '' : path;
const picture = (run, person, name) => source(`runs/${run.id}/${folderOf(person)}/${name}`);

// The heading and its stop button stay in place; only the returned part is redrawn.
function liveFrame(run) {
  const stop = el('button', {class: 'button stop', type: 'button', onclick: async () => {
    stop.disabled = true;
    stop.textContent = 'Stopping';
    await call(`api/runs/${run.id}/stop`, {}).catch(() => {});
  }}, 'Stop');
  const stage = el('div');
  show(heading(run, stop), stage);
  return stage;
}

// With `acting`, show that step: the picture it was decided on, marked where the persona acts.
function live(run, stage, person, acting = null) {
  if (!person) {
    stage.replaceChildren(el('p', {class: 'waiting'}, 'Opening the site'));
    return;
  }
  const step = acting ?? person.steps.at(-1);
  const steps = acting ? person.steps.slice(0, acting.number) : person.steps;
  const shot = acting?.screenshot ?? person.current?.screenshot ?? 'final.png';
  const number = acting?.number ?? person.current?.number ?? person.steps.length;
  const later = run.names.slice(run.chosen.indexOf(idOf(person)) + 1);
  const left = run.tries - person.try;
  const next = later.length || !left ? (later.length ? `Next: ${later.join(', ')}` : 'Last persona.') + (left ? ` Then everyone has ${plural(left, 'more try', 'more tries')}.` : '')
    : `Next: try ${person.try + 1} of ${run.tries}, starting with ${run.names[0]}`;
  const status = acting ? actionLine(acting, DOING)
    : person.outcome !== null ? 'Commenting on the run' : 'Looking at the screen and deciding';
  // Keep the picture that is already there, so the view does not flash.
  const image = el('img', {alt: `The screen ${person.persona} is looking at`, src: picture(run, person, shot)});
  const old = stage.querySelector('.shot img');
  stage.replaceChildren(colour(el('div', {class: 'live'},
    shotFrame(person, old?.src === image.src ? old : image, acting ? marker(acting, 'press now-pressed') : null),
    el('div', {class: 'now'},
      el('div', {}, el('h2', {class: 'who'}, person.persona), el('p', {class: 'quiet'}, aboutOf(person))),
      el('p', {}, (run.tries > 1 ? `Try ${person.try} of ${run.tries}. ` : '') + `Step ${number} of ${person.step_limit}`),
      el('p', {class: acting ? 'doing' : 'doing waiting quiet', role: 'status'}, status),
      stuckLine(steps, acting ? steps.length - 1 : -1),
      step ? el('div', {}, el('p', {class: 'quiet'}, acting ? 'Thought' : 'Last thought'),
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
  const word = NOT_PRESSED.includes(r?.reach) ? 'Could not get there with the keyboard' : words[step.kind];
  return word + (label ? `: ${label}` : '') + (what ? ` (“${what}”)` : '');
}

// Same as in keyboard.py: the persona without a mouse never got to press these.
const NOT_PRESSED = ['unreachable', 'perhaps_unreachable', 'several', 'gone', 'too_far'];

// How many times the same spot was pressed with nothing happening, for each step.
function pileUp(steps) {
  const seen = {};
  return steps.map(s => {
    const r = s.result, t = r?.target;
    if (s.kind !== 'click' || !t || r.changed || r.blocked_url || t.editable || t.options.length || NOT_PRESSED.includes(r.reach) || r.intent === 'miss' || (t.beside && r.intent !== 'match')) return 0;
    const key = s.url + ' ' + t.key;
    return seen[key] = (seen[key] || 0) + 1;
  });
}

function stuckLine(steps, index, choose) {
  const piles = pileUp(steps);
  return el('div', {class: 'stuck-line', role: 'group', 'aria-label': 'Steps'}, steps.map((s, i) => {
    const bar = el('i');
    bar.style.height = 12 + Math.min(piles[i], 12) * 5 + 'px';
    const label = `Step ${i + 1}: ${ACTIONS[s.kind]}` + (piles[i] ? `, page did not change (${piles[i]} so far)` : '');
    return el('button', {
      type: 'button', class: piles[i] ? 'stuck' : '', 'aria-label': label, title: label,
      disabled: !choose, onclick: () => choose(i), ...(i === index ? {'aria-current': 'step'} : {}),
    }, bar);
  }));
}

// One player for each persona. With several tries, buttons choose which of them it shows.
function personPlayer(run, tries) {
  const id = idOf(tries[0]);
  if (!run.repeated) return Object.assign(player(run, tries[0]), {id, choose() {}});
  const about = run.repeated.people.find(p => p.persona_id === id);
  const players = tries.map(p => player(run, p, true));
  let now = 0, blurOn = false;
  const place = el('div');
  const buttons = tries.map((p, i) => el('button', {type: 'button', onclick: () => pick(i)},
    el('strong', {}, `Try ${p.try}`), el('span', {}, SHORT_OUTCOMES[p.outcome] ?? 'Cut off')));
  function pick(i) {
    now = i;
    place.replaceChildren(players[i].node);
    buttons.forEach((b, n) => b.setAttribute('aria-pressed', String(n === i)));
    players[i].blur(blurOn); // it needs the size on the page, which a hidden player does not have
  }
  const node = colour(el('section', {class: 'player', 'aria-label': tries[0].persona},
    el('header', {}, el('div', {}, el('h2', {class: 'who'}, tries[0].persona), el('p', {class: 'quiet'}, aboutOf(tries[0]))),
      el('strong', {}, about.finished ? reached(about.completed, about.finished) : 'No try was finished')),
    el('div', {class: 'tries-picker', role: 'group', 'aria-label': `Tries of ${tries[0].persona}`}, buttons),
    place), id);
  pick(0);
  return {
    node, id, get frames() { return players[now].frames; }, get index() { return players[now].index; },
    go: to => players[now].go(to),
    choose: person => pick(tries.indexOf(person)),
    blur(on) { blurOn = on; players[now].blur(on); },
  };
}

function player(run, person, inside = false) {
  let index = 0;
  const frames = person.steps.length + 1; // the last one is the page the persona left behind
  const image = el('img', {});
  const frame = shotFrame(person, image);
  const count = el('span', {role: 'status'});
  const line = el('div');
  const thought = el('p', {class: 'thought'});
  const back = el('button', {class: 'step', type: 'button', 'aria-label': 'Previous step', onclick: () => go(index - 1)}, '‹');
  const next = el('button', {class: 'step', type: 'button', 'aria-label': 'Next step', onclick: () => go(index + 1)}, '›');
  const piles = pileUp(person.steps);

  function go(to, focusLine = false) {
    index = Math.max(0, Math.min(frames - 1, to));
    const step = person.steps[index];
    image.src = picture(run, person, step ? step.screenshot : 'final.png');
    image.alt = step ? `${person.persona}, screen at step ${index + 1}` : `${person.persona}, last screen`;
    frame.replaceChildren(image, marker(step, piles[index] ? 'press' : 'press fine'));
    count.textContent = step ? `Step ${index + 1} of ${person.steps.length}` : 'Last screen';
    thought.replaceChildren(...(step ? describe(step) : [OUTCOMES[person.outcome] + '.']));
    back.disabled = index === 0;
    next.disabled = index === frames - 1;
    line.replaceChildren(stuckLine(person.steps, index, i => go(i, true)));
    if (focusLine) line.querySelector('[aria-current]')?.focus();
  }

  const node = colour(el(inside ? 'div' : 'section', {class: inside ? 'one-try' : 'player', ...(inside ? {} : {'aria-label': person.persona})},
    inside ? el('p', {}, OUTCOMES[person.outcome] ?? 'Cut off') : el('header', {},
      el('div', {}, el('h2', {class: 'who'}, person.persona), el('p', {class: 'quiet'}, aboutOf(person))),
      el('strong', {}, OUTCOMES[person.outcome] ?? 'Cut off')),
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
    ...(r?.dialogs ?? []).map(d => `The site showed a message: “${d}”`),
    r?.blocked_url ? `This link leads to another site (${r.blocked_url}). The tool did not go there.` : '',
  ].filter(Boolean).join(' ');
  return [el('strong', {}, actionLine(step, ACTIONS)), el('br'), step.thought, extra ? el('br') : '', extra];
}

// ---- Before and after

const GROUPS = {
  gone: ['Gone', 'The tool looked at the same spot again, and this time it was fine.'],
  still: ['Still there', ''],
  new: ['New in this run', 'Either it is new, or nobody came across it before.'],
  unproven: ['Not seen again, but not proven', 'These did not come up this time. That alone does not mean they are fixed.'],
};

// Fills `place` with what changed since an earlier run of the same task, if there is one.
// `picked` hears which run that is.
async function comparison(run, place, turn, picked, before) {
  let found;
  try {
    found = saved ? saved.comparison : await call(`api/runs/${run.id}/comparison` + (before ? `?before=${before}` : ''));
  } catch (e) {
    if (turn === visit) place.replaceChildren(alertBox(e.message));
    return;
  }
  if (turn !== visit || !found?.choices.length) return;
  picked(found.before);
  const pick = el('select', {id: 'before', onchange: async () => {
    await comparison(run, place, turn, picked, pick.value);
    place.querySelector('select')?.focus();
  }}, found.choices.map(c => el('option', {value: c.id}, when(c.created))));
  pick.value = found.before;
  const groups = Object.entries(GROUPS).map(([status, words]) => [words, found.problems.filter(p => p.status === status)]);
  const [gone, still, fresh, unproven] = groups.map(([, list]) => list.length);
  const ending = side => side.tries > 1 ? reached(side.completed, side.tries)
    : `${OUTCOMES[side.outcome] ?? 'Cut off'}, ${plural(side.steps, 'step')}`;
  const often = found.people.some(p => p.before.tries > 1 || p.after.tries > 1);
  place.replaceChildren(el('section', {class: 'compared', 'aria-labelledby': 'compared-title'},
    el('div', {class: 'title-row'}, el('h2', {id: 'compared-title'}, 'What changed since the earlier run'),
      saved ? el('p', {class: 'quiet'}, `Compared with ${pick.selectedOptions[0].text}`)
        : el('div', {class: 'pick'}, el('label', {for: 'before'}, 'Compare with'), pick, el('a', {href: '#/run/' + found.before}, 'Open it'))),
    el('p', {class: 'sum'}, found.problems.length
      ? `${gone} gone, ${still} still there, ${fresh} new` + (unproven ? `, ${unproven} not proven either way` : '')
      : 'Neither run has a finding to compare.'),
    el('ul', {class: 'endings'}, found.people.map(p => colour(el('li', {}, el('strong', {class: 'who'}, p.persona), ' ',
      el('span', {}, ending(p.before)), el('span', {'aria-hidden': 'true'}, ' → '), el('span', {class: 'unseen'}, ', now: '),
      el('strong', {}, ending(p.after))), p.persona_id))),
    found.left_out.length ? el('p', {class: 'quiet'}, `Not compared: ${found.left_out.join(', ')}. Only personas that took part in both runs with the same limits are.`) : null,
    groups.filter(([, list]) => list.length).map(([[title, note], list]) => el('section', {class: 'group'},
      el('h3', {}, `${title} (${list.length})`), note ? el('p', {class: 'quiet'}, note) : null,
      el('ul', {}, list.map(p => problem(run, found.before, p))))),
    el('p', {class: 'quiet'}, 'Model’s comments and personas’ own mistakes are not compared. '
      + (often ? '“Still there” means that at least one try met the problem. A few tries can still miss one.'
        : 'Each persona tried once in each run and may take another way next time, so run it again before you rely on this.'))));
}

function problem(run, before, p) {
  const shot = (id, side, title) => {
    if (!side) return null;
    const [w, h] = viewport(side), frame = shotFrame(side,
      el('img', {alt: `${title}: the screen of ${side.persona}`, src: source(`runs/${id}/${folderOf(side)}/${side.screenshot}`)}),
      side.spot ? marker({x: side.spot[0], y: side.spot[1]}, 'press') : null);
    if (h > w) frame.style.maxWidth = '130px';
    return el('figure', {}, frame, el('figcaption', {class: 'quiet'}, title));
  };
  return el('li', {class: 'problem'},
    el('div', {class: 'pictures'}, shot(before, p.before, 'Before'), shot(run.id, p.after, p.before ? 'After' : 'Now')),
    el('div', {}, el('p', {}, tagOf(p), el('strong', {}, p.who.join(', '))),
      el('h4', {}, p.message), p.why ? el('p', {}, p.why) : null,
      el('p', {class: 'quiet break'}, `Page: ${p.page}`)));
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
  }}, 'Run again' + (run.tries > 1 ? ` (${run.tries} tries each)` : ''));
  const people = run.personas.filter(p => p.steps.length);
  const file = `api/runs/${run.id}/file`;
  const download = el('a', {class: 'button plain', href: file, download: ''}, 'Download report');
  const players = [...new Set(people.map(idOf))].map(id => personPlayer(run, people.filter(p => idOf(p) === id)));
  const playerOf = p => players.find(q => q.id === idOf(p));
  const status = run.status === 'stopped' ? 'The run was stopped. You can see what happened up to that point.' : run.error;

  let playing = false;
  const play = el('button', {class: 'button plain', type: 'button', onclick: async () => {
    playing = !playing;
    play.textContent = playing ? 'Pause' : 'Play together';
    if (!playing) return;
    if (players.every(p => p.index === p.frames - 1)) players.forEach(p => p.go(0));
    while (playing && turn === visit && players.some(p => p.index < p.frames - 1)) {
      await new Promise(done => setTimeout(done, 1400));
      if (playing) players.forEach(p => p.go(p.index + 1));
    }
    playing = false;
    play.textContent = 'Play together';
  }}, 'Play together');
  const blurred = people.some(p => p.blur);
  const eyes = el('input', {type: 'checkbox', onchange: () => players.forEach(p => p.blur(eyes.checked))});

  const findings = run.repeated
    ? run.repeated.findings.map(entry => {
      const p = people.find(q => idOf(q) === entry.persona_id && q.try === entry.try);
      return finding(run, p, p.findings[entry.finding], playerOf(p), entry);
    })
    : people.flatMap(p => p.findings.filter(f => !f.set_aside).map(f => finding(run, p, f, playerOf(p))));
  const aside = people.flatMap(p => p.findings.filter(f => f.set_aside).map(f => setAside(p, f, run.repeated)));
  const complete = run.status === 'done';
  const changes = el('div');
  show(saved ? heading(run) : heading(run, people.length ? download : null, again), errors,
    saved || !people.length ? null : el('p', {class: 'quiet download-note'},
      'The report downloads as one file that opens in any browser. It holds every screenshot of this run, so look through it before you send it to anyone.'),
    status ? el('p', {class: 'message note', role: 'status'}, status) : null,
    changes,
    ...(players.length ? [
      el('div', {class: 'together'}, play,
        blurred ? el('label', {}, eyes, 'Blur the picture as the persona with low vision sees it') : null),
      el('div', {class: 'players'}, players.map(p => p.node)),
      el('section', {class: 'findings'}, el('h2', {}, 'Findings'),
        el('p', {class: 'quiet'}, findings.length
          ? '“Measured” means the tool saw it itself. “Unclear” means it is not known whether the site or the persona is to blame. “Persona’s mistake” is not a problem of the site. “Model’s comment” is only what the model says, and it can be wrong.'
          : complete ? 'Nothing was measured in this run that held anyone up. That does not prove the site has no problems.' : 'No findings, because the run did not finish.'),
        run.repeated && findings.length ? el('p', {class: 'quiet'}, 'The same problem is listed once for each persona, with the number of tries that met it. The picture and the details come from one of them. Only a few tries were made, so read the numbers as a hint and not as a rate.') : null,
        findings),
      aside.length ? el('section', {class: 'aside quiet'}, el('h2', {}, 'Not counted as findings'),
        el('p', {}, 'Here the persona called the text small or pale, and the tool’s own measurement says otherwise.'),
        el('ul', {}, aside)) : null,
      run.untried ? untried(run.untried) : null,
    ] : []),
    el('p', {class: 'limits quiet'}, LIMITS, saved ? [' Made with ', el('a', {href: 'https://github.com/OmerCN1/stuckpoint'}, 'Stuckpoint'), '.'] : null));
  if (complete) comparison(run, changes, turn, before => { download.href = `${file}?before=${before}`; });
}

// ---- What no persona used

const KINDS = {button: 'button', link: 'link', field: 'field', frame: 'embedded page'};
const SHOWN_PER_PAGE = 8;

function untried(found) {
  const pages = [...new Set(found.controls.map(c => c.page))];
  return el('section', {class: 'untried', 'aria-labelledby': 'untried-title'},
    el('h2', {id: 'untried-title'}, 'What nobody tried'),
    el('p', {class: 'quiet'}, !found.total ? 'The tool saw no buttons, links or fields on the pages.'
      : found.controls.length
        ? `The personas used ${found.used} of the ${found.total} buttons, links and fields they came across. This run cannot say whether the rest work. Being on this list does not mean that something is wrong.`
        : `The personas used all ${found.total} buttons, links and fields they came across.`),
    pages.map(page => {
      const controls = found.controls.filter(c => c.page === page);
      // Links come last, because most of them only lead to another page.
      const items = [...controls.filter(c => c.kind !== 'link'), ...controls.filter(c => c.kind === 'link')].map(untriedControl);
      const rest = items.slice(SHOWN_PER_PAGE);
      return el('section', {}, el('h3', {class: 'break'}, page),
        el('ul', {}, items.slice(0, SHOWN_PER_PAGE)),
        rest.length ? el('details', {}, el('summary', {}, `Show ${rest.length} more`), el('ul', {}, rest)) : null);
    }));
}

function untriedControl(c) {
  const notes = [
    c.used ? `${c.used} of ${c.count} with this name used` : c.count > 1 ? `${c.count} with this name` : '',
    c.off ? 'switched off the whole time' : c.in_sight ? '' : 'never on the screen without scrolling to it',
    c.away ? 'leads away from the site' : '',
  ].filter(Boolean).join(', ');
  return el('li', {}, c.name ? el('strong', {}, c.name) : el('em', {}, 'No name'), ` ${KINDS[c.kind]}`,
    notes ? el('span', {class: 'quiet'}, `, ${notes}`) : null);
}

function tagOf(f) {
  if (f.persona_mistake) return el('span', {class: 'tag opinion'}, 'Persona’s mistake');
  return el('span', {class: `tag ${f.label === 'Measured' ? 'measured' : 'opinion'}`}, f.label);
}

function setAside(person, f, repeated) {
  return el('li', {}, el('p', {}, el('strong', {}, person.persona + (repeated ? `, try ${person.try}: ` : ': ')), `“${f.message}”`), el('p', {}, f.note));
}

// How often a problem came up, and whether the other tries came across the same control.
function howOften(entry) {
  if (entry.opinion) return `Said after try ${entry.try}`;
  if (!entry.seen) return `Seen in try ${entry.tries.join(' and ')}, which was cut off`;
  return `Seen in ${entry.seen} of ${plural(entry.of, 'try', 'tries')}`;
}

function inTheOthers({seen, others}) {
  if (!others || !seen) return '';
  const inTries = n => `In ${plural(n, 'other try', 'other tries')}`;
  return [
    others.fine ? `${inTries(others.fine)} the same control was used and this did not come up.` : '',
    others.vain ? `${inTries(others.vain)} it was pressed without any change too, but too few times to count.` : '',
    others.unused ? `${inTries(others.unused)} this control was not used, which says nothing about it.` : '',
  ].filter(Boolean).join(' ');
}

function finding(run, person, f, itsPlayer, entry) {
  const step = person.steps[f.step - 1];
  const spot = el('span', {class: 'press'});
  spot.hidden = !f.spot && !['repeated_click', 'missed_click', 'external_link', 'refilled', 'unseen_answer', 'out_of_reach'].includes(f.kind);
  const [x, y] = f.spot ?? [step?.x ?? 0, step?.y ?? 0];
  spot.style.left = x / 10 + '%';
  spot.style.top = y / 10 + '%';
  const picked = el('button', {class: 'shot', type: 'button', 'aria-label': `${person.persona}: show step ${f.step} in the player`, onclick: () => {
    itsPlayer.choose(person);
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
        el('strong', {class: 'who'}, person.persona), entry ? el('strong', {class: 'often'}, howOften(entry)) : null),
      el('h3', {}, f.message),
      entry && inTheOthers(entry) ? el('p', {}, inTheOthers(entry)) : null,
      el('dl', {},
        el('dt', {}, 'Where'), el('dd', {}, (f.place ? `“${f.place}”, ` : '') + `${path}, ` + (entry ? `try ${person.try}, ` : '') + `step ${f.step}`),
        f.thought ? [el('dt', {}, 'Thought'), el('dd', {}, f.thought)] : null,
        f.fix ? [el('dt', {}, 'Suggestion'), el('dd', {}, f.fix)] : null),
      f.note ? el('p', {class: 'quiet'}, f.note) : null,
      f.comment ? el('div', {class: 'comment'},
        el('p', {}, el('span', {class: 'tag opinion'}, f.comment.label)),
        el('p', {}, f.comment.why),
        f.comment.fix ? el('p', {}, el('span', {class: 'quiet'}, 'Its suggestion: '), f.comment.fix) : null,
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
if (saved) {
  report(saved.run, visit);
} else {
  addEventListener('hashchange', open);
  open();
}
