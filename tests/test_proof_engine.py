import unittest
from balanced_smc.proof_engine import Candle, analyze, ema, atr

class ProofEngineTests(unittest.TestCase):
    def rising(self,n=30):
        return [Candle(str(i),100+i*.1,100+i*.1+.3,100+i*.1-.3,100+i*.1+.1,100) for i in range(n)]
    def test_ema_seed(self):
        self.assertIsNone(ema([1,2,3],2)[0])
        self.assertAlmostEqual(ema([1,2,3],2)[2],2.5)
    def test_atr_requires_prior_close(self):
        self.assertIsNone(atr(self.rising(10),14))
        self.assertGreater(atr(self.rising(20),14),0)
    def test_short_history_fails_closed(self):
        self.assertEqual(analyze(self.rising(10))["decision"],"NO_TRADE")
    def test_neutral_bias_not_fabricated(self):
        result=analyze(self.rising(),htf_bias="neutral")
        self.assertFalse(result.get("evidence",{}).get("htf",False))
    def test_invalid_bias_rejected(self):
        with self.assertRaises(ValueError): analyze(self.rising(),htf_bias="up")
    def test_invalid_ohlc_rejected(self):
        with self.assertRaises(ValueError):
            Candle.from_mapping({"open":10,"high":9,"low":8,"close":9.5})
    def test_signal_has_bounded_risk_and_2r_target(self):
        rows=[]
        for i in range(28):
            p=100+i*.1
            rows.append(Candle(str(i),p,p+.2,p-.2,p+.1,100))
        rows += [Candle("28",103.1,103.3,102.6,102.8,100),
                 Candle("29",103.0,105.7,103.0,105.5,150)]
        result=analyze(rows,htf_bias="bullish",min_score=81)
        self.assertEqual(result["decision"],"BUY")
        self.assertGreater(result["entry"],result["stop_loss"])
        self.assertAlmostEqual(result["take_profits"][1],
                               result["entry"]+2*(result["entry"]-result["stop_loss"]))

if __name__=="__main__": unittest.main()
