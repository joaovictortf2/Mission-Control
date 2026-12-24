import base64, json, pathlib, struct, unittest, zipfile
import branding
ROOT=pathlib.Path(__file__).resolve().parents[1]

class BrandingTests(unittest.TestCase):
    def test_official_icon_frames(self):
        raw=branding.ICO.read_bytes()
        self.assertEqual(struct.unpack_from('<HHH',raw),(0,1,7))
        sizes=[]
        for i in range(7):
            w,h,_,_,planes,bits,n,offset=struct.unpack_from('<BBBBHHII',raw,6+16*i)
            self.assertEqual(w,h)
            self.assertEqual((planes,bits),(1,32))
            self.assertLessEqual(offset+n,len(raw))
            self.assertEqual(raw[offset:offset+8],b'\x89PNG\r\n\x1a\n')
            sizes.append(w or 256)
        self.assertEqual(sizes,[16,24,32,48,64,128,256])

    def test_dashboard_contains_real_icon(self):
        data=base64.b64encode(branding.PNG.read_bytes()).decode()
        html=branding.dashboard_html()
        self.assertIn('data:image/png;base64,'+data,html)
        self.assertNotIn('<!-- MC_ICON -->',html)

    def test_update_contains_both_icon_files(self):
        manifest=json.loads((ROOT/'updates/latest.json').read_text())
        with zipfile.ZipFile(ROOT/'updates'/manifest['package']) as z:
            for p in (branding.PNG,branding.ICO):
                self.assertIn(p.name,manifest['files'])
                self.assertEqual(z.read(p.name),p.read_bytes())

if __name__=='__main__':unittest.main()
