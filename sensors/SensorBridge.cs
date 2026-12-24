using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using LibreHardwareMonitor.Hardware;

namespace SensorBridge
{
    class Program
    {
        static Computer _computer;
        static volatile bool _stop = false;

        [DllImport("kernel32.dll", SetLastError = true)]
        static extern IntPtr OpenProcess(uint access, bool inherit, int pid);

        [DllImport("kernel32.dll", SetLastError = true)]
        static extern uint WaitForSingleObject(IntPtr h, uint ms);

        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool CloseHandle(IntPtr h);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern IntPtr CreateFileW(string lpFileName, uint dwDesiredAccess, uint dwShareMode,
            IntPtr lpSecurityAttributes, uint dwCreationDisposition, uint dwFlagsAndAttributes, IntPtr hTemplateFile);

        static bool PawnIoPresent()
        {
            IntPtr h = CreateFileW("\\\\?\\GLOBALROOT\\Device\\PawnIO", 0xC0000000, 3, IntPtr.Zero, 3, 0, IntPtr.Zero);
            if (h == new IntPtr(-1) || h == IntPtr.Zero) return false;
            CloseHandle(h);
            return true;
        }

        static void EnsurePawnIo()
        {
            try
            {
                if (PawnIoPresent()) return;
                string baseDir = AppDomain.CurrentDomain.BaseDirectory;
                string setup = Path.Combine(baseDir, "PawnIO_setup.exe");
                if (!File.Exists(setup)) return;
                ProcessStartInfo psi = new ProcessStartInfo(setup, "-install -silent");
                psi.WorkingDirectory = baseDir;
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                Process pr = Process.Start(psi);
                if (pr != null)
                {
                    pr.WaitForExit(60000);
                }
                for (int i = 0; i < 20 && !PawnIoPresent(); i++) Thread.Sleep(150);
            }
            catch { }
        }

        static string F(double v)
        {
            return v.ToString("0.###", CultureInfo.InvariantCulture);
        }

        static void Add(StringBuilder sb, ref int n, string key, double? val)
        {
            if (!val.HasValue) return;
            double v = val.Value;
            if (double.IsNaN(v) || double.IsInfinity(v)) return;
            sb.Append(n++ == 0 ? "" : ",").Append('"').Append(key).Append("\":").Append(F(v));
        }

        static void WriteAtomic(string path, string text)
        {
            try
            {
                string dir = Path.GetDirectoryName(path);
                if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir)) Directory.CreateDirectory(dir);
                string tmp = path + ".tmp";
                File.WriteAllText(tmp, text, new UTF8Encoding(false));
                for (int i = 0; i < 4; i++)
                {
                    try
                    {
                        if (File.Exists(path)) File.Delete(path);
                        File.Move(tmp, path);
                        return;
                    }
                    catch
                    {
                        Thread.Sleep(12);
                    }
                }
                File.Copy(tmp, path, true);
                try { File.Delete(tmp); } catch { }
            }
            catch { }
        }

        // Priority of CPU temperature sensors across Intel and AMD naming schemes.
        static int CpuTempRank(string nm)
        {
            if (nm == "CPU Package") return 0;
            bool tctl = nm.IndexOf("Tctl", StringComparison.OrdinalIgnoreCase) >= 0
                     || nm.IndexOf("Tdie", StringComparison.OrdinalIgnoreCase) >= 0;
            if (tctl && nm.StartsWith("Core")) return 1;
            if (nm == "Core Max") return 2;
            if (nm == "Core Average") return 3;
            if (nm.IndexOf("Distance", StringComparison.OrdinalIgnoreCase) >= 0
                || nm.IndexOf("TjMax", StringComparison.OrdinalIgnoreCase) >= 0
                || nm.IndexOf("Critical", StringComparison.OrdinalIgnoreCase) >= 0
                || nm.IndexOf("Warning", StringComparison.OrdinalIgnoreCase) >= 0) return 99;
            if (nm.StartsWith("Core") || nm.StartsWith("CPU") || nm.StartsWith("Package")) return 4;
            return 99;
        }

        static string Build(bool json)
        {
            double? cpuT = null, cpuPkgP = null, cpuAltP = null;
            double? cpuClock = null;
            double? gpuT = null, gpuFanPct = null, gpuFanRaw = null, gpuP = null, gpuClock = null;
            double? igpuT = null;
            bool discreteGpu = false;

            if (_computer != null)
            {
                foreach (IHardware hw in _computer.Hardware)
                {
                    try { hw.Update(); } catch { }
                    HardwareType ht = hw.HardwareType;
                    int hCpuRank = 99;
                    double? hCpuT = null, hPkgP = null, hAnyP = null, hMaxClock = null;
                    double? hGpuT = null, hFanPct = null, hFanRaw = null, hGpuP = null, hGpuClk = null;
                    foreach (ISensor s in hw.Sensors)
                    {
                        if (s == null || !s.Value.HasValue) continue;
                        double v = s.Value.Value;
                        if (double.IsNaN(v) || double.IsInfinity(v)) continue;
                        string nm = s.Name ?? "";
                        SensorType st = s.SensorType;
                        if (st == SensorType.Temperature)
                        {
                            if (ht == HardwareType.Cpu)
                            {
                                int r = CpuTempRank(nm);
                                if (r < 50)
                                {
                                    if (r < hCpuRank)
                                    {
                                        hCpuRank = r;
                                        hCpuT = v;
                                    }
                                    else if (r == hCpuRank && hCpuT.HasValue && v > hCpuT.Value)
                                    {
                                        hCpuT = v;
                                    }
                                }
                            }
                            else if (ht == HardwareType.GpuAmd || ht == HardwareType.GpuNvidia || ht == HardwareType.GpuIntel)
                            {
                                if (nm == "GPU Core") hGpuT = v;
                                else if (nm.StartsWith("GPU") && hGpuT == null
                                         && nm.IndexOf("Memory", StringComparison.OrdinalIgnoreCase) < 0
                                         && nm.IndexOf("Hot", StringComparison.OrdinalIgnoreCase) < 0
                                         && nm.IndexOf("VRM", StringComparison.OrdinalIgnoreCase) < 0) hGpuT = v;
                            }
                        }
                        else if (st == SensorType.Clock)
                        {
                            if (ht == HardwareType.Cpu)
                            {
                                if (nm.IndexOf("Core", StringComparison.OrdinalIgnoreCase) >= 0
                                    && nm.IndexOf("Bus", StringComparison.OrdinalIgnoreCase) < 0)
                                {
                                    if (!hMaxClock.HasValue || v > hMaxClock.Value) hMaxClock = v;
                                }
                            }
                            else if (nm == "GPU Core") hGpuClk = v;
                        }
                        else if (st == SensorType.Power)
                        {
                            if (ht == HardwareType.Cpu)
                            {
                                if (nm == "CPU Package" || nm == "Package Power")
                                {
                                    if (!hPkgP.HasValue || v > hPkgP.Value) hPkgP = v;
                                }
                                else if (nm.IndexOf("Package", StringComparison.OrdinalIgnoreCase) >= 0)
                                {
                                    if (!hPkgP.HasValue || v > hPkgP.Value) hPkgP = v;
                                }
                                else if (!hAnyP.HasValue || v > hAnyP.Value)
                                {
                                    hAnyP = v;
                                }
                            }
                            else if (nm == "GPU Package" || nm == "GPU Power" || nm == "GPU Board Power") hGpuP = v;
                        }
                        else if (st == SensorType.Control)
                        {
                            if (nm.StartsWith("GPU Fan") && v >= 0 && v <= 100) hFanPct = v;
                        }
                        else if (st == SensorType.Fan)
                        {
                            if (nm.StartsWith("GPU Fan") && hFanRaw == null) hFanRaw = v;
                        }
                    }

                    if (ht == HardwareType.Cpu)
                    {
                        if (hCpuT.HasValue && (cpuT == null || hCpuT.Value > cpuT.Value || hCpuRank == 0)) cpuT = hCpuT;
                        if (hPkgP.HasValue && (!cpuPkgP.HasValue || hPkgP.Value > cpuPkgP.Value)) cpuPkgP = hPkgP;
                        if (hAnyP.HasValue && (!cpuAltP.HasValue || hAnyP.Value > cpuAltP.Value)) cpuAltP = hAnyP;
                        if (hMaxClock.HasValue && (!cpuClock.HasValue || hMaxClock.Value > cpuClock.Value)) cpuClock = hMaxClock;
                    }
                    else if (ht == HardwareType.GpuAmd || ht == HardwareType.GpuNvidia || ht == HardwareType.GpuIntel)
                    {
                        if (ht == HardwareType.GpuIntel)
                        {
                            if (!igpuT.HasValue && hGpuT.HasValue) igpuT = hGpuT;
                        }
                        else if (!discreteGpu)
                        {
                            discreteGpu = true;
                            gpuT = hGpuT;
                            gpuFanPct = hFanPct;
                            gpuFanRaw = hFanRaw;
                            gpuP = hGpuP;
                            gpuClock = hGpuClk;
                        }
                    }
                }
            }

            double? tempCpu = cpuT;
            if (tempCpu.HasValue && (tempCpu.Value < 5 || tempCpu.Value > 125)) tempCpu = null;
            double? tempGpu = gpuT.HasValue ? gpuT : igpuT;
            if (tempGpu.HasValue && (tempGpu.Value < 5 || tempGpu.Value > 125)) tempGpu = null;
            double? fanGpu = gpuFanPct;
            if (!fanGpu.HasValue && gpuFanRaw.HasValue && gpuFanRaw.Value <= 100) fanGpu = gpuFanRaw;
            if (fanGpu.HasValue) fanGpu = Math.Max(0.0, Math.Min(100.0, fanGpu.Value));
            double? pwrRaw = cpuPkgP.HasValue ? cpuPkgP : cpuAltP;
            double? pwrCpu = (pwrRaw.HasValue && pwrRaw.Value > 0.2) ? pwrRaw : (double?)null;
            double? pwrGpu = (gpuP.HasValue && gpuP.Value > 0.2) ? gpuP : (double?)null;
            double? ghzCpu = (cpuClock.HasValue && cpuClock.Value > 100) ? (double?)(cpuClock.Value / 1000.0) : null;
            double? ghzGpu = (gpuClock.HasValue && gpuClock.Value > 20) ? (double?)(gpuClock.Value / 1000.0) : null;

            StringBuilder sb = new StringBuilder(256);
            if (!json)
            {
                sb.Append("t=").Append(F(DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() / 1000.0)).Append('\n');
                if (tempCpu.HasValue) sb.Append("Temperature\tCpu\tCPU\tCPU Package\t").Append(F(tempCpu.Value)).Append('\n');
                if (tempGpu.HasValue) sb.Append("Temperature\tGpu\tGPU\tGPU Core\t").Append(F(tempGpu.Value)).Append('\n');
                if (fanGpu.HasValue) sb.Append("Control\tGpu\tGPU\tGPU Fan\t").Append(F(fanGpu.Value)).Append('\n');
                if (pwrCpu.HasValue) sb.Append("Power\tCpu\tCPU\tCPU Package\t").Append(F(pwrCpu.Value)).Append('\n');
                if (pwrGpu.HasValue) sb.Append("Power\tGpu\tGPU\tGPU Package\t").Append(F(pwrGpu.Value)).Append('\n');
                if (ghzCpu.HasValue) sb.Append("Clock\tCpu\tCPU\tCPU Core\t").Append(F(ghzCpu.Value)).Append('\n');
                if (ghzGpu.HasValue) sb.Append("Clock\tGpu\tGPU\tGPU Core\t").Append(F(ghzGpu.Value)).Append('\n');
                return sb.ToString();
            }

            double ts = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() / 1000.0;
            int n = 0;
            sb.Append('{');
            sb.Append("\"t\":").Append(F(ts));
            n = 1;
            Add(sb, ref n, "temp_cpu", tempCpu);
            Add(sb, ref n, "temp_gpu", tempGpu);
            Add(sb, ref n, "fan_gpu", fanGpu);
            Add(sb, ref n, "pwr_cpu", pwrCpu);
            Add(sb, ref n, "pwr_gpu", pwrGpu);
            Add(sb, ref n, "ghz_cpu", ghzCpu);
            Add(sb, ref n, "ghz_gpu", ghzGpu);
            sb.Append('}');
            return sb.ToString();
        }

        static void Main(string[] args)
        {
            int interval = 700;
            string outPath = null;
            int parentPid = 0;
            try { if (args.Length > 0) interval = Math.Max(200, int.Parse(args[0], CultureInfo.InvariantCulture)); } catch { }
            if (args.Length > 1 && !string.IsNullOrEmpty(args[1])) outPath = args[1];
            try { if (args.Length > 2) parentPid = int.Parse(args[2], CultureInfo.InvariantCulture); } catch { }

            EnsurePawnIo();
            try
            {
                _computer = new Computer()
                {
                    IsCpuEnabled = true,
                    IsGpuEnabled = true,
                    IsMemoryEnabled = false,
                    IsMotherboardEnabled = false,
                    IsControllerEnabled = false,
                    IsStorageEnabled = false,
                    IsNetworkEnabled = false
                };
                _computer.Open();
            }
            catch (Exception e)
            {
                try { Console.Error.WriteLine("OPENERR " + e.GetType().Name + ": " + e.Message); } catch { }
            }

            if (outPath == null)
            {
                Thread inTh = new Thread(delegate ()
                {
                    try { while (Console.In.ReadLine() != null) { } } catch { }
                    _stop = true;
                });
                inTh.IsBackground = true;
                inTh.Start();
            }

            if (parentPid > 0)
            {
                try
                {
                    IntPtr hp = OpenProcess(0x00100000, false, parentPid);
                    if (hp != IntPtr.Zero)
                    {
                        Thread watch = new Thread(delegate ()
                        {
                            try { WaitForSingleObject(hp, 0xFFFFFFFF); } catch { }
                            _stop = true;
                        });
                        watch.IsBackground = true;
                        watch.Start();
                    }
                }
                catch { }
            }

            while (!_stop)
            {
                try
                {
                    string body = Build(outPath != null);
                    if (outPath != null) WriteAtomic(outPath, body);
                    else
                    {
                        Console.Write("BEGIN\n" + body + "END\n");
                        Console.Out.Flush();
                    }
                }
                catch (Exception e)
                {
                    try { Console.Error.WriteLine("ERR " + e.Message); } catch { }
                }
                int step = Math.Max(50, Math.Min(100, interval));
                for (int waited = 0; waited < interval && !_stop; waited += step)
                    Thread.Sleep(Math.Min(step, interval - waited));
            }
            try { if (_computer != null) _computer.Close(); } catch { }
        }
    }
}
