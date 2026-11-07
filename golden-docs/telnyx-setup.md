# Telnyx → LiveKit outbound trunk

One-time setup behind step 2 of the README's [quick start](../README.md#quick-start). It ends
with the trunk id in `.env`; then run `uv run soop check`.

LiveKit's own phone numbers are inbound-only, so outbound calls go through a carrier trunk. A
Telnyx trial account can only call numbers you have verified, so the account has to be at the
Paid level. LiveKit's [Telnyx guide](https://docs.livekit.io/telephony/start/providers/telnyx/)
covers the same steps.

Menu names below are from the Telnyx portal's Voice Suite (sidebar → Voice Suite).

1. **Upgrade Telnyx to Paid**: add a card and the $10 minimum top-up.
2. **Buy a number**: Phone Numbers → Buy number, any US local number (about $1 a month). It is
   the caller ID the clinic sees.
3. **Outbound voice profile**: Outbound Voice → Outbound Voice Profiles. The account's
   *Default* profile (service plan Global) works; Create Profile makes a dedicated one (traffic
   type *Conversational*).
4. **SIP connection**: SIP Trunking → Create SIP Connection. The wizard's pages:
   - Name it (for example `soop-livekit`), pick *FQDN*, Next.
   - *+ Add FQDN*: your LiveKit project's SIP host, port 5060, DNS record type A. The LiveKit
     dashboard's Settings page shows a SIP URI such as `sip:abcd1234.sip.livekit.cloud`; the
     host is the part after `sip:`.
   - *Outbound calls authentication*: choose a username and a strong password. LiveKit sends
     them when it places a call. Next.
   - *Configuration*: Next (defaults).
   - *Inbound settings*: destination and origination number formats +E.164, SIP transport
     protocol *TCP*, your region. Next.
   - *Outbound settings*: the outbound voice profile from step 3. Next.
   - *Numbers*: link the number from step 2 to the connection, then Complete.
5. **Create the LiveKit outbound trunk** with address `sip.telnyx.com`, the number, the
   connection's username and password, and an `X-Telnyx-Username` header carrying the
   username. Without that header Telnyx may authenticate the call by source IP alone and match
   another customer's connection; with it, Telnyx always asks for the password. The dashboard's
   form (Telephony → SIP trunks → Create new trunk → Outbound trunk) has no header field, so
   either paste this into its *JSON editor* tab:

   ```json
   {
     "name": "soop-telnyx",
     "address": "sip.telnyx.com",
     "numbers": ["+1NXXNXXXXXX"],
     "auth_username": "<username>",
     "auth_password": "<password>",
     "headers": { "X-Telnyx-Username": "<username>" }
   }
   ```

   or create it with this project's own LiveKit client, which prompts for the values so the
   password stays out of shell history:

   ```bash
   read -rp "Telnyx number (+1...): " SIP_NUMBER
   read -rp "Connection username: " SIP_AUTH_USERNAME
   read -rsp "Connection password: " SIP_AUTH_PASSWORD; echo
   export SIP_NUMBER SIP_AUTH_USERNAME SIP_AUTH_PASSWORD
   uv run --env-file .env python - <<'EOF'
   import asyncio, os
   from livekit import api

   async def main():
       username = os.environ["SIP_AUTH_USERNAME"]
       async with api.LiveKitAPI() as lk:
           trunk = await lk.sip.create_outbound_trunk(api.CreateSIPOutboundTrunkRequest(
               trunk=api.SIPOutboundTrunkInfo(
                   name="soop-telnyx",
                   address="sip.telnyx.com",
                   numbers=[os.environ["SIP_NUMBER"]],
                   auth_username=username,
                   auth_password=os.environ["SIP_AUTH_PASSWORD"],
                   headers={"X-Telnyx-Username": username},
               )))
           print(trunk.sip_trunk_id)

   asyncio.run(main())
   EOF
   unset SIP_AUTH_PASSWORD
   ```

6. **Save the trunk id** (`ST_...`, printed by the script or listed under Telephony → SIP
   trunks) in `.env` as `SIP_OUTBOUND_TRUNK_ID`.
