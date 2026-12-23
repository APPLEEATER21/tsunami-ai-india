import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models.predict import predict_one

def test_tsunami():
    r = predict_one(9.1, 30, 3.3, 95.98)
    assert r["label"] == 1
    assert r["probability"] > 0.5

def test_inland():
    r = predict_one(7.7, 16, 23.4, 70.2)
    assert r["label"] == 0

def test_small():
    r = predict_one(4.5, 10, 10, 70)
    assert r["label"] == 0

if __name__ == "__main__":
    test_tsunami(); test_inland(); test_small()
    print("all tests passed")
