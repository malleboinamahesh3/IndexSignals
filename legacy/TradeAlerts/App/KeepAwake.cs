using System.Runtime.InteropServices;

namespace TradeAlerts.App;

/// <summary>
/// Asks Windows not to sleep while the app runs (the screen may still turn off). Uses a dedicated thread,
/// because the request belongs to the thread that made it. Does nothing on other systems.
/// </summary>
public sealed class KeepAwake : IDisposable
{
    private const uint EsContinuous = 0x80000000;
    private const uint EsSystemRequired = 0x00000001;

    private readonly ManualResetEventSlim _stop = new(false);
    private readonly Thread? _thread;

    public KeepAwake()
    {
        if (!OperatingSystem.IsWindows())
        {
            return;
        }

        _thread = new Thread(() =>
        {
            try
            {
                SetThreadExecutionState(EsContinuous | EsSystemRequired);
                _stop.Wait();
                SetThreadExecutionState(EsContinuous);
            }
            catch (Exception)
            {
                // Not critical; the PC may simply be allowed to sleep.
            }
        })
        {
            IsBackground = true,
            Name = "KeepAwake"
        };
        _thread.Start();
    }

    public void Dispose()
    {
        _stop.Set();
        _thread?.Join(TimeSpan.FromSeconds(2));
        _stop.Dispose();
    }

    [DllImport("kernel32.dll")]
    private static extern uint SetThreadExecutionState(uint esFlags);
}
