# Security

Glassbox is a lab for one person on one computer. Only the newest commit on `main` gets fixes.

## Report a problem

Do not open a public issue. Use GitHub's private form: [open a private report](https://github.com/hwennnn/glassbox/security/advisories/new). Only you and the maintainer can read it. If the form does not open, open an issue that asks for a private contact and says nothing about the problem.

Say what you found, how to see it, and what somebody could gain. Do not send a real API key. There is one maintainer, so there is no promised response time and no reward.

## What the code does today

- The server listens on `127.0.0.1` only. There is no option for another address.
- It has no login. Every program on your computer can use it.
- A web page from another site cannot use it: the server checks the `Host`, `Origin` and `Sec-Fetch-Site` headers.
- The SQL page can read and cannot write.
- A real model is off unless you set one up. Then the text of every prompt goes to that endpoint. The API key is read from the environment.
- Everything it saves is in `data/`, as plain text. Do not share that folder if you wrote something private in the chat.

Hostile text inside the lessons (an invoice that gives orders, a mail that lies) is there on purpose. It is not a problem to report, unless it gets out of the lab.
