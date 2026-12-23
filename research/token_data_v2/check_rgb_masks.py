"""Synthetic indexing tests only. No synthetic rows enter model training."""
import unittest
from unittest.mock import patch
import torch
from torch import nn
import rgb_supervision as rgb


class ViewTests(unittest.TestCase):
    @staticmethod
    def fake(complete, limit, view):
        return {"train":[("both","p",("b",),[1.]*32), (view,"p",("e",),[2.]*32)]}

    @patch("rgb_supervision.load", side_effect=fake.__func__)
    def test_camera_masks_and_extra_gradients(self, _):
        cfg = {}
        keys, x, mask, words = rgb.build(
            [{"id":"both"},{"id":"front"},{"id":"none"}], {"b":2,"e":3}, cfg)
        self.assertEqual(keys, ["both","front","none","side"])
        self.assertEqual(mask.sum(1).tolist(), [64,32,0,32])
        self.assertEqual((cfg["front"],cfg["side"],cfg["extra"]), (2,2,1))

        class Tiny(nn.Module):
            def __init__(self):
                super().__init__()
                self.enc = nn.Embedding(4,64)

            def encode(self, t, n):
                return self.enc(t).transpose(0,1), None

        torch.manual_seed(1729)
        model = Tiny()
        head = nn.Linear(64,64)
        params = list(model.parameters())+list(head.parameters())
        opt = torch.optim.Adam(params)
        old = model.enc.weight.detach().clone()
        observed=torch.zeros_like(mask[3:],dtype=torch.int16)
        self.assertGreater(rgb.extra_steps(model,head,params,opt,words,x[3:],mask[3:],.1,observed),0)
        self.assertTrue(torch.equal(observed,mask[3:].short()))
        self.assertFalse(torch.equal(old,model.enc.weight))
        self.assertTrue(torch.equal(old[:3],model.enc.weight[:3]))

    def test_duplicate_label(self):
        item = ("one","video",("text",),[1.]*32)
        with patch("rgb_supervision.load",return_value={"train":[item,item]}):
            with self.assertRaises(ValueError):
                rgb.build([],{},{})


if __name__ == "__main__":
    unittest.main()
