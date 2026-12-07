import backtest
import strategy


def test_decide_buffer():
    assert strategy.decide(101.5, 100, False) == "hold_spy"
    assert strategy.decide(100.5, 100, False) == "hold_cash"   # inside buffer, stay out
    assert strategy.decide(99.5, 100, True) == "hold_spy"      # inside buffer, stay in
    assert strategy.decide(98.5, 100, True) == "hold_cash"


def test_backtest_sells_in_crash():
    closes = [100 + i * 0.1 for i in range(400)] + [140 - i for i in range(80)]
    v, h, w, hw, trades = backtest.run(closes)
    assert trades >= 2 and v > h and w > hw


if __name__ == "__main__":
    test_decide_buffer(); test_backtest_sells_in_crash(); print("all tests passed")
