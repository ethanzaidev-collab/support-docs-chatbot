---
title: "Connect your identity provider with SAML"
category: integrations
audience: public
updated: 2026-08-25
---
## Before you start

You need the Business plan, the owner role and access to your DNS settings.

## Steps

1. Open Settings > Security > Single sign-on and add your email domain.
2. Add the TXT record we show you to your DNS and select Verify.
3. Copy the sign-on address and entity ID into your identity provider.
4. Paste your provider's metadata address and select Test connection.
5. When the test works, switch on Require single sign-on.

## If the test fails

Check that the identity provider sends the email address as the NameID. A clock that is more than 3 minutes off also makes the test fail.
