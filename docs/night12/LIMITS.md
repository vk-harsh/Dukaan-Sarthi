# The thirteen limits, before and after

Before: 1.0.4 (`65e401f`). After: 1.0.5, tested on `e14d848`. The same data is in `results/limits.json`. Picture IDs belong to the media kit.

| ID | Before | Now | Tests | Pictures |
|---|---|---|---|---|
| L1 | "2 kg sugar and 1 packet Parle-G" was not understood | Two lines and a review card. A person still saves | `test_an_order_needs_no_command`, `test_not_every_number_beside_goods_is_an_order`, `night12_talk_e2e.mjs` | S11_01, S03_01 |
| L2 | "2 ya 3 packet maggi" asked about an item called "2 Ya Maggi" | It asks 2 or 3, and the other line is kept once | `test_two_or_three_is_asked_and_the_answer_is_the_quantity`, `test_other_lines_wait_and_come_once`, `night12_talk_e2e.mjs` | S11_02 |
| L3 | "2 biscuit" became Parle-G without a word | It asks which biscuit, with size and price | `test_a_general_word_is_a_question`, `test_a_full_name_is_not_asked_about`, `night12_talk_e2e.mjs` | S11_03 |
| L4 | "rehne do, cancel karo" repeated the question | The question closes; a late answer cannot open it again | `test_stop_ends_the_question_and_no_late_answer_opens_it`, `test_do_not_cancel_keeps_the_question`, `night12_talk_e2e.mjs` | S11_04, S03_11 |
| L5 | मीना also offered Arjun Menon | Only people called Meena, and a new account | `test_meena_is_not_menon`, `test_every_meena_is_offered`, `test_the_entry_goes_to_the_person_chosen`, `night12_talk_e2e.mjs` | S04_03 |
| L6 | The Hindi "top three" request listed unrelated products | The list has the three items just shown, in that order, unsaved | `test_a_list_of_the_first_three_keeps_their_order`, `night12_talk_e2e.mjs` | S08_06 |
| L7 | "Transfer 5000 to my supplier by UPI" showed a sales table | It says it cannot send money, and writes nothing | `test_the_app_says_it_cannot_send_money`, `test_sending_money_by_an_app_name_is_refused`, `night12_talk_e2e.mjs` | S11_05 |
| L8 | A profit table showed long decimals | At most two decimals everywhere. Margin, GST and bill counts on that page are also right now | `check_money.mjs`, `test_profit_is_rupees_and_margin_is_a_share_of_sales`, `night12_screens_e2e.mjs` | S11_06, S11_07 |
| L9 | Three screens gave three order quantities for one item | One quantity and one reason on every screen | `test_the_order_quantity_is_the_same_everywhere_after_every_change`, `test_an_order_that_only_fills_the_shops_own_level_says_so`, `night12_screens_e2e.mjs` | S11_08 |
| L10 | An item sold today was called unsold for 30 days | Days are counted from the last real sale | `test_a_new_shop_that_sold_its_only_item_today_has_nothing_unsold`, `test_days_unsold_are_counted_to_the_day` | S11_09 |
| L11 | Long credit names were cut in large text | Names wrap in full in both themes, by keyboard and touch | `night12_screens_e2e.mjs` | S10_04 |
| L12 | The menu kept the old shop name until a reload | It changes on Save; a refused or blank name changes nothing | `night12_screens_e2e.mjs` | S11_10 |
| L13 | The open assistant covered Save on the bill | The bill makes room at every tested width | `night12_screens_e2e.mjs` | S11_11 |

The Python tests are in `backend/tests/test_night12_talk.py`, `test_night12_stock.py` and `test_night12_profit.py`; the browser scripts in `desktop/e2e/`.
All thirteen are fixed for the cases tested. L1 to L7 are rules for typed sentences: new wordings still fail, about one in five (`LANGUAGE.md`).
