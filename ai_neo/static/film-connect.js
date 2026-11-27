// The destination comes from validated OAuth discovery on the server.
// Navigate from a document, so form-action 'self' can remain enforced.
const authorizationLink = document.getElementById('film-authorize');
if (authorizationLink) window.location.replace(authorizationLink.href);
