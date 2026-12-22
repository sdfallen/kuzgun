// What the PC is playing, as 16 kHz mono 16-bit samples on stdout, in step with
// the clock: silence is written while nothing plays. Ends when stdin closes.
using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;

static class Sound
{
    const int Rate = 16000, Ahead = 60; // ms of sound a slow start may be behind the clock before silence fills in

    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class Devices { }
    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IDevices
    {
        void EnumAudioEndpoints();
        void GetDefaultAudioEndpoint(int flow, int role, out IDevice device);
    }
    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IDevice
    {
        void Activate([In] ref Guid iid, int context, IntPtr parameters, [MarshalAs(UnmanagedType.IUnknown)] out object client);
        void OpenPropertyStore();
        void GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
    }
    [ComImport, Guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IClient
    {
        void Initialize(int share, uint flags, long buffer, long period, ref Format format, IntPtr session);
        void GetBufferSize(out uint frames);
        void GetStreamLatency();
        void GetCurrentPadding(out uint frames);
        void IsFormatSupported();
        void GetMixFormat();
        void GetDevicePeriod();
        void Start();
        void Stop();
        void Reset();
        void SetEventHandle();
        void GetService([In] ref Guid iid, [MarshalAs(UnmanagedType.IUnknown)] out object service);
    }
    [ComImport, Guid("C8ADBD64-E71E-48A0-A4DE-185C395CD317"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ICapture
    {
        [PreserveSig] int GetBuffer(out IntPtr data, out uint frames, out uint flags, IntPtr position, IntPtr clock);
        [PreserveSig] int ReleaseBuffer(uint frames);
        [PreserveSig] int GetNextPacketSize(out uint frames);
    }
    [StructLayout(LayoutKind.Sequential, Pack = 2)]
    struct Format { public short Tag, Channels; public int Rate, Bytes; public short Align, Bits, Extra; }

    static IDevice Speakers(out string id)
    {
        IDevice device;
        ((IDevices)new Devices()).GetDefaultAudioEndpoint(0, 0, out device);
        device.GetId(out id);
        return device;
    }

    public static void Run()
    {
        var over = new ManualResetEvent(false);
        new Thread(() => { while (Console.In.Read() >= 0) { } over.Set(); }) { IsBackground = true }.Start();
        var output = Console.OpenStandardOutput();
        var clock = Stopwatch.StartNew();
        long written = 0; // samples
        while (!over.WaitOne(0))
        {
            string id;
            Guid clientId = typeof(IClient).GUID, captureId = typeof(ICapture).GUID;
            object found;
            Speakers(out id).Activate(ref clientId, 23, IntPtr.Zero, out found);
            var client = (IClient)found;
            var format = new Format { Tag = 1, Channels = 1, Rate = Rate, Bytes = Rate * 2, Align = 2, Bits = 16 };
            // Shared, loopback, and Windows converts from whatever the speakers use.
            client.Initialize(0, 0x00020000u | 0x80000000u | 0x08000000u, 2000000, 0, ref format, IntPtr.Zero);
            client.GetService(ref captureId, out found);
            var capture = (ICapture)found;
            client.Start();
            long look = clock.ElapsedMilliseconds + 2000;
            while (!over.WaitOne(20))
            {
                uint frames, flags;
                IntPtr data;
                int state;
                while ((state = capture.GetNextPacketSize(out frames)) == 0 && frames > 0)
                {
                    if ((state = capture.GetBuffer(out data, out frames, out flags, IntPtr.Zero, IntPtr.Zero)) != 0) break;
                    var bytes = new byte[frames * 2];
                    if ((flags & 2) == 0) Marshal.Copy(data, bytes, 0, bytes.Length); // 2: silent
                    capture.ReleaseBuffer(frames);
                    output.Write(bytes, 0, bytes.Length);
                    written += frames;
                }
                long missing = (clock.ElapsedMilliseconds - Ahead) * Rate / 1000 - written;
                if (missing > 0) { output.Write(new byte[missing * 2], 0, (int)missing * 2); written += missing; }
                output.Flush();
                if (state != 0) break; // the device went away
                if (clock.ElapsedMilliseconds > look) // headphones were plugged in: follow the sound
                {
                    look = clock.ElapsedMilliseconds + 2000;
                    string now;
                    Speakers(out now);
                    if (now != id) break;
                }
            }
            try { client.Stop(); } catch (COMException) { }
        }
    }
}
