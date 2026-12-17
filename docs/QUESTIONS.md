# Open Questions for Project Owner (`docs/QUESTIONS.md`)

1. **Plan Pricing (`E4`):** What INR prices (monthly / annual / one-time) do you want set for `Lite`, `Plus`, and `Pro` in commercial packaging? Left out intentionally so code never invents commercial pricing.
2. **EULA & Data-After-Expiry Policy (`E4`):** Currently expired/invalid licences fall back cleanly to `Lite` while keeping 100% of billing, khata, daybook, and export features usable. Should trial length remain 14 days? Confirm final EULA wording before commercial distribution.
3. **Project Licence (`J3`):** Under what open-source or proprietary commercial licence will you distribute `dukaan-sarthi` itself? Confirm compatibility with all third-party MIT/BSD/Apache-2.0/MPL-2.0 packages listed in `THIRD_PARTY_NOTICES.md`.
4. **GST & Tax Invoice Format (`F4`):** Confirm with a Chartered Accountant whether specific HSN/SAC columns, composition-scheme bill headers, or state code fields are required for your target kirana shopkeepers before live GST filing use.
