# Walkthrough preparation (review before submission)

1. Run the project and create an account; set vegetarian + peanut allergy.
2. Send “spicy under 300 in 30 minutes”, inspect tool calls and cart. Try “yes” before preview (should not order), then after preview.
3. Explain how `allowed()` in commerce.py applies permanent diet and allergy restrictions, and why the agent cannot bypass these rules.
4. Create a token with /api/eval/token and connect MCP Inspector to /mcp. List tools and call search_restaurants. Try a forbidden dish and fake confirmation.
5. Describe the database tables and why preview snapshots are immutable. What if the cart changes or two requests reuse a token? Transaction + used flag.
6. Explain Haversine ETA, and why city centre fallback is an approximation.
7. Describe two actual evaluation misses: no safe dessert in those cities/budget, refusal rather than unsafe recommendation.
8. Explain optional LLM planner versus deterministic fallback. Never claim a model call happened if it didn't.
9. Explain what AI helped with (initial code, docs, tests, debugging). Talk about the experiments and improvements you personally validate, not invented contributions.
10. Review limitations and perform a public deployment end-to-end test before certifying.

## Suggested demo
Profile: Hyderabad, veg, peanut allergy, ₹500. Message: spicy vegetarian under ₹300. Confirm preview, track order. Change quantity in another order. Try a shellfish request, and a high-value bulk order. Demonstrate authentication and expired/reused confirmation failure.
