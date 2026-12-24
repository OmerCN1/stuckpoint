// The page says what is missing.
const warnAboutMissing = missing => {
  document.getElementById('message').textContent = 'Eksik: ' + missing.join(', ');
};
