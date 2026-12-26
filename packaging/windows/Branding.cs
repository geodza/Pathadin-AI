// Build with the .NET Framework C# compiler and System.Drawing.dll.
// The Windows build passes the output directory as the sole argument.
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;

internal static class Branding
{
    // Keep these colours and the 30-unit grid in sync with static/index.html.
    static readonly Color Green = Color.FromArgb(0x14, 0x58, 0x4e);
    static readonly Color Paper = Color.FromArgb(0xf2, 0xfa, 0xf6);
    static readonly Color Rose = Color.FromArgb(0xd4, 0x88, 0xa2);
    static readonly Color Mint = Color.FromArgb(0x97, 0xe7, 0xc8);

    static Graphics Canvas(Bitmap image, float width)
    {
        Graphics g = Graphics.FromImage(image);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.PixelOffsetMode = PixelOffsetMode.Half;
        g.ScaleTransform(image.Width / width, image.Width / width);
        return g;
    }

    static void RoundRect(Graphics g, Color color, float x, float y, float w, float h, float r)
    {
        float d = 2 * r;
        using (GraphicsPath path = new GraphicsPath())
        using (Brush brush = new SolidBrush(color))
        {
            path.AddArc(x, y, d, d, 180, 90);
            path.AddArc(x + w - d, y, d, d, 270, 90);
            path.AddArc(x + w - d, y + h - d, d, d, 0, 90);
            path.AddArc(x, y + h - d, d, d, 90, 90);
            path.CloseFigure();
            g.FillPath(brush, path);
        }
    }

    static void Slide(Graphics g, float lineWidth)
    {
        GraphicsState saved = g.Save();
        g.TranslateTransform(15, 15);
        g.RotateTransform(-32);
        RoundRect(g, Paper, -10, -5, 20, 10, 2);
        using (Pen pen = new Pen(Green, lineWidth))
        using (Brush tissue = new SolidBrush(Rose))
        {
            g.DrawLine(pen, -5, -5, -5, 5);
            g.FillEllipse(tissue, -1, -3, 6, 6);
        }
        g.Restore(saved);
    }

    static void Logo(Graphics g, int pixels)
    {
        RoundRect(g, Green, 0, 0, 30, 30, 8);
        Slide(g, Math.Max(1f, 27f / pixels));
    }

    static Bitmap IconImage(int n)
    {
        using (Bitmap source = new Bitmap(4 * n, 4 * n, PixelFormat.Format32bppArgb))
        {
            using (Graphics g = Canvas(source, 30))
                Logo(g, n);
            Bitmap result = new Bitmap(n, n, PixelFormat.Format32bppArgb);
            using (Graphics g = Graphics.FromImage(result))
            {
                g.CompositingMode = CompositingMode.SourceCopy;
                g.PixelOffsetMode = PixelOffsetMode.Half;
                g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                g.DrawImage(source, new Rectangle(0, 0, n, n), 0, 0, 4*n, 4*n, GraphicsUnit.Pixel);
            }
            return result;
        }
    }

    // Uncompressed BGRA DIBs also work with the classic C# resource compiler.
    static int MaskStride(int n) { return ((n + 31) / 32) * 4; }

    static void WriteIcon(string file)
    {
        int[] sizes = { 16, 24, 32, 48, 64, 128, 256 };
        using (BinaryWriter writer = new BinaryWriter(File.Create(file)))
        {
            writer.Write((ushort)0);
            writer.Write((ushort)1);
            writer.Write((ushort)sizes.Length);
            int offset = 6 + 16 * sizes.Length;
            foreach (int n in sizes)
            {
                int bytes = 40 + n * (4 * n + MaskStride(n));
                writer.Write((byte)(n % 256));
                writer.Write((byte)(n % 256));
                writer.Write((ushort)0);
                writer.Write((ushort)1);
                writer.Write((ushort)32);
                writer.Write(bytes);
                writer.Write(offset);
                offset += bytes;
            }
            foreach (int n in sizes)
            using (Bitmap image = IconImage(n))
            {
                writer.Write(40);
                writer.Write(n);
                writer.Write(n * 2); // XOR colour data followed by AND mask
                writer.Write((ushort)1);
                writer.Write((ushort)32);
                writer.Write(0);
                writer.Write(4 * n * n);
                writer.Write(new byte[16]);
                byte[] mask = new byte[n * MaskStride(n)];
                for (int row = 0; row < n; row++)
                for (int x = 0; x < n; x++)
                {
                    Color c = image.GetPixel(x, n - 1 - row);
                    writer.Write(c.ToArgb());
                    if (c.A == 0)
                        mask[row * MaskStride(n) + x / 8] |= (byte)(128 >> (x & 7));
                }
                writer.Write(mask);
            }
        }
    }

    static void Wordmark(Graphics g)
    {
        using (FontFamily family = new FontFamily("Segoe UI"))
        using (GraphicsPath name = new GraphicsPath())
        using (GraphicsPath ai = new GraphicsPath())
        using (Brush white = new SolidBrush(Paper))
        using (Brush accent = new SolidBrush(Color.FromArgb(246, 180, 203)))
        {
            name.AddString("Pathadin", family, (int)FontStyle.Bold, 18, PointF.Empty, StringFormat.GenericTypographic);
            ai.AddString("AI", family, (int)FontStyle.Bold, 18, PointF.Empty, StringFormat.GenericTypographic);
            RectangleF box = name.GetBounds(), suffix = ai.GetBounds();
            float left = (164 - box.Width - suffix.Width - 5) / 2;
            GraphicsState saved = g.Save();
            g.TranslateTransform(left - box.Left, 24 - box.Top);
            g.FillPath(white, name);
            g.TranslateTransform(box.Right + 5 - suffix.Left, 0);
            g.FillPath(accent, ai);
            g.Restore(saved);
        }
    }

    static PointF CellPoint(double a, float radius, double phase)
    {
        double r = radius * (1 + 0.1 * Math.Sin(3*a + phase) + 0.06 * Math.Cos(5*a));
        return new PointF((float)(r * Math.Cos(a)), (float)(r * Math.Sin(a)));
    }

    // A band of original gland contours at the lower edge of the wizard.
    static void Gland(Graphics g, float x, float y, float size, float angle, int alpha)
    {
        GraphicsState saved = g.Save();
        g.TranslateTransform(x, y);
        g.RotateTransform(angle);
        g.ScaleTransform(size, size * 0.81f);
        PointF[] outer = new PointF[34], inner = new PointF[34];
        for (int i = 0; i < outer.Length; i++)
        {
            double a = i * 2 * Math.PI / outer.Length;
            outer[i] = CellPoint(a, 1, angle);
            inner[i] = CellPoint(a, 0.44f, angle + 0.45);
        }
        using (Pen border = new Pen(Color.FromArgb(alpha, Mint), 0.75f / size))
        using (Brush tint = new SolidBrush(Color.FromArgb(alpha / 4, Mint)))
        using (Brush nuclei = new SolidBrush(Color.FromArgb(alpha + 12, Mint)))
        using (GraphicsPath ring = new GraphicsPath(FillMode.Alternate))
        {
            ring.AddClosedCurve(outer);
            ring.AddClosedCurve(inner);
            g.FillPath(tint, ring);
            g.DrawPath(border, ring);
            const int count = 19;
            for (int i = 0; i < count; i++)
            {
                double a = i * 2 * Math.PI / count;
                PointF p = CellPoint(a, 0.73f, angle);
                GraphicsState location = g.Save();
                g.TranslateTransform(p.X, p.Y);
                g.RotateTransform((float)(a * 180 / Math.PI) + 17 * (float)Math.Cos(i*4));
                g.FillEllipse(nuclei, -0.10f, -0.048f, 0.2f, 0.096f);
                g.Restore(location);
            }
        }
        g.Restore(saved);
    }

    static void WriteWizard(string file)
    {
        using (Bitmap image = new Bitmap(492, 942, PixelFormat.Format24bppRgb))
        using (Graphics g = Canvas(image, 164))
        using (Brush background = new LinearGradientBrush(new Point(-4, -4), new Point(168, 318),
            Color.FromArgb(12, 61, 58), Color.FromArgb(24, 110, 93)))
        {
            g.FillRectangle(background, 0, 0, 164, 314);
            Wordmark(g);
            Gland(g, -12, 261, 39, -32, 63);
            Gland(g, 49, 306, 38, 38, 98);
            Gland(g, 79, 252, 22, -15, 55);
            Gland(g, 136, 270, 35, -53, 91);
            Gland(g, 106, 320, 21, 64, 61);
            Gland(g, 169, 210, 26, -8, 41);
            Gland(g, 172, 321, 27, -2, 84);
            using (Pen edge = new Pen(Color.FromArgb(78, Mint), 0.6f))
            using (Brush lens = new SolidBrush(Color.FromArgb(14, Mint)))
            {
                g.FillEllipse(lens, 24, 72, 116, 116);
                g.DrawEllipse(edge, 24, 72, 116, 116);
                for (int i = 0; i < 60; i++)
                {
                    double a = Math.PI * i / 30;
                    float dx = (float)Math.Cos(a), dy = (float)Math.Sin(a);
                    float r = i % 5 == 0 ? 66 : 63;
                    g.DrawLine(edge, 82+61*dx, 130+61*dy, 82+r*dx, 130+r*dy);
                }
            }
            g.TranslateTransform(22, 70);
            g.ScaleTransform(4, 4);
            Slide(g, 0.82f);
            image.Save(file, ImageFormat.Bmp);
        }
    }

    static void WriteHeader(string file)
    {
        using (Bitmap image = new Bitmap(165, 165, PixelFormat.Format24bppRgb))
        using (Graphics g = Canvas(image, 40))
        {
            g.Clear(Color.White);
            g.TranslateTransform(5, 5);
            Logo(g, 124);
            image.Save(file, ImageFormat.Bmp);
        }
    }

    static int Main(string[] args)
    {
        if (args.Length != 1)
        {
            Console.Error.WriteLine("Usage: Branding.exe <output-directory>");
            return 2;
        }
        Directory.CreateDirectory(args[0]);
        WriteIcon(Path.Combine(args[0], "Pathadin.ico"));
        WriteWizard(Path.Combine(args[0], "Wizard.bmp"));
        WriteHeader(Path.Combine(args[0], "Header.bmp"));
        return 0;
    }
}
