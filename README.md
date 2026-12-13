# PasteRead — Render deploy bundle (prepared 2026-12-12, NOT deployed)

Copy of the live PasteRead space (v3) plus the pages a public, findable,
ad-supported site needs. Original space untouched.

## What's in here
- `public/index.html` — the tool, unchanged except: search/social meta
  (title, description, Open Graph), real favicon, footer links to
  About / Privacy / Terms / Contact. Ad slot + "AD SLOT — PASTE HERE"
  marker intact.
- `public/about.html`, `public/privacy.html`, `public/terms.html` — new.
  Privacy page carries the Google advertising-cookie disclosure AdSense
  requires. Contact: rmg@datamolecular.com.
- `public/robots.txt`, `public/sitemap.xml` — assume host
  `pasteread.onrender.com`; update if Render assigns a different name.
- `public/ads.txt.example` — DO NOT deploy as ads.txt until it carries
  Bob's real publisher ID; a wrong ads.txt blocks all ad requests.
  Rename to `ads.txt` and fill in `pub-…` only after AdSense signup.
- `render.yaml` — Render static site, publish path `./public`, no build.

## The pathway, corrected (checked 2026-12-12)
1. The current public muse.ai link is shareable but not findable and
   not a site Bob can submit to an ad network — he doesn't control its
   HTML head, root, or ads.txt. It stays as the demo/share link.
2. Deploy this bundle as a Render static site (free; Bob already has a
   Render account). Render static sites get an `onrender.com` address;
   `onrender.com` is on the Public Suffix List, and AdSense accepts
   subdomains on public-suffix platforms as sites — so
   `pasteread.onrender.com` (if the name is free) is submittable in
   principle. A custom domain can be attached later for free.
3. AdSense signup needs a **Google Account** — so Bob's Gmail identity,
   not the Randombullshit Outlook address (that correction matters:
   one AdSense account per publisher, payee name/tax/address must be
   the person/company the money lands on, PIN verification by mail).
4. Add the site in AdSense, place the verification code/meta in the
   `<head>` of `index.html` (Dwight can do this paste), request review.
   Review is days to a few weeks and is NOT guaranteed — a single-tool
   page can be rejected as low-value content; the About/Privacy/Terms
   pages and real usage are the mitigation. No traffic minimum.
5. On approval: paste the ad unit into the marked slot, publish
   `ads.txt` with the real publisher ID, submit sitemap in Search
   Console. Only then does the slot earn.

## Bob's hand vs Dwight's
- Bob only: AdSense account creation (Google sign-in, payee/tax/banking,
  PIN). Nothing else needs his credentials typed by anyone else.
- Dwight on Bob's word: Render deploy from this bundle, verification-code
  paste, ads.txt fill-in, Search Console sitemap submission.

Sources: Google AdSense Help (create account / eligibility / site
management — public-suffix subdomains), Render docs (static sites).
