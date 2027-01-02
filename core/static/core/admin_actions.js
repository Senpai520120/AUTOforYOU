// A button of the object page that acts at once asks first. A file, not inline: the CSP forbids inline scripts.
document.addEventListener('submit', (event) => {
  const question = event.submitter?.dataset.confirm;
  if (question && !window.confirm(question)) event.preventDefault();
});
