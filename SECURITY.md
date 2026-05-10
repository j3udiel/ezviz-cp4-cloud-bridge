# Security

This project uses unofficial EZVIZ cloud behavior and stores sensitive local runtime data.

Do not publish:

- `.env`
- `output/`
- `output/ezviz_token.json`
- downloaded device metadata
- downloaded images

The bridge has no built-in authentication. Bind it only to trusted networks or protect it with a reverse proxy/VPN.

If credentials or tokens are leaked, rotate the EZVIZ password and clear active login terminals in the EZVIZ app/account page.
