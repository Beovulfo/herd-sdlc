Build the sign-up form in index.html (plain HTML, CSS and JavaScript in this repository, no libraries, no build step;
it must work when index.html is opened straight from disk).

- Three fields, each with a visible label: "Email", "Password" and "Confirm password". The password fields hide what
  is typed.
- A "Create account" button. It is disabled until all three fields are valid.
- Email is valid when it has text, then one @, then text with a dot in it (a@b.co is valid; a@b and @b.co are not).
  Password is valid with at least 8 characters. Confirm password is valid when it equals Password.
- When a field loses focus and is not valid, show one error message for it, in an element with role="alert", right
  after the field: "Enter a valid email address.", "Use at least 8 characters." or "Passwords do not match.". The
  message goes away as soon as the field is valid.
- Pressing "Create account" replaces the form with a heading "Welcome, <email>!" showing the email as typed. Nothing is
  sent anywhere.
