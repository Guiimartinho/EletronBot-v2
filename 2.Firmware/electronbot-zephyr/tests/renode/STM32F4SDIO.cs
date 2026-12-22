// The STM32F405's SDIO on Renode: the model of the STM32F7's SDMMC, which is almost the
// same, with what the F4's driver needs of it and that one leaves out.
using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.Bus;

namespace Antmicro.Renode.Peripherals.SD
{
    public class STM32F4SDIO : STM32FSDMMC, IDoubleWordPeripheral
    {
        public STM32F4SDIO(IMachine machine) : base(machine)
        {
        }

        // A command that expects no answer is sent, whether there is a card or not.
        void IDoubleWordPeripheral.WriteDoubleWord(long offset, uint value)
        {
            WriteDoubleWord(offset, value);
            if(offset == Command)
            {
                sentToNobody = RegisteredPeripheral == null && (value & WaitForResponse) == 0;
            }
            else if(offset == ClearFlags && (value & CommandSent) != 0)
            {
                sentToNobody = false;
            }
        }

        // Two more flags in STA: there is data to read, and there is data on its way.
        uint IDoubleWordPeripheral.ReadDoubleWord(long offset)
        {
            var value = ReadDoubleWord(offset);
            if(offset == Status)
            {
                if(sentToNobody)
                {
                    value = (value & ~CommandTimeout) | CommandSent;
                }
                if((value & ReceiveFifoEmpty) == 0)
                {
                    value |= ReceiveDataAvailable;
                }
                var command = ReadDoubleWord(Command) & 0x3F;
                if((value & DataEnd) == 0 && (command == 17 || command == 18 || command == 51))
                {
                    value |= ReceiveActive;
                }
            }
            return value;
        }

        // The DMA goes on asking until it has it all.
        protected override void ReadCard(SDCard sdCard, uint size)
        {
            base.ReadCard(sdCard, size);
            var before = -1;
            while(ReadDataBuffer.Count > 0 && ReadDataBuffer.Count != before)
            {
                before = ReadDataBuffer.Count;
                DMAReceive.Blink();
            }
        }

        private bool sentToNobody;

        private const long Command = 0x0C;
        private const long Status = 0x34;
        private const long ClearFlags = 0x38;
        private const uint WaitForResponse = 3u << 6;
        private const uint CommandTimeout = 1u << 2;
        private const uint CommandSent = 1u << 7;
        private const uint DataEnd = 1u << 8;
        private const uint ReceiveActive = 1u << 13;
        private const uint ReceiveFifoEmpty = 1u << 19;
        private const uint ReceiveDataAvailable = 1u << 21;
    }
}
