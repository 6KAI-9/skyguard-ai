"""The evaluation harness (ROADMAP §14).

§17.2 is emphatic about the ordering inside P3: the baseline ladder and the
evaluation harness come before any model, because "you cannot tell if a model
helps without it". This package is that harness. It holds no detector and no
model -- only the arithmetic that turns a column of flags into the numbers
§14.3's table is made of, so that every row of that table is scored by exactly
the same code.
"""
