// The STM32F405's SDIO on Renode: the model of the STM32F7's SDMMC, which is almost the
// same, with what the F4's driver needs of it and that one leaves out.
using System;
using System.Collections.Generic;
using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.Bus;

namespace Antmicro.Renode.Peripherals.SD
{
    public class STM32F4SDIO : STM32FSDMMC, IDoubleWordPeripheral
    {
        public STM32F4SDIO(IMachine machine) : base(machine)
        {
        }

        // For a test: the card goes away right after it was told that there is nothing more to
        // write, while it is still at it.
        public bool TakenOutWhileItWrites { get; set; }

        void IDoubleWordPeripheral.WriteDoubleWord(long offset, uint value)
        {
            if(offset == Fifo)
            {
                toCard.Enqueue(value);
                WriteCard();
                return;
            }
            WriteDoubleWord(offset, value);
            switch(offset)
            {
            case Command:
                // One that expects no answer is sent, whether there is a card or not.
                sentToNobody = RegisteredPeripheral == null && (value & WaitForResponse) == 0;
                if(TakenOutWhileItWrites && (value & 0x3F) == StopTransmission
                   && (ReadDoubleWord(DataControl) & FromCard) == 0)
                {
                    TakenOutWhileItWrites = false;
                    Unregister(RegisteredPeripheral);
                }
                break;
            case DataControl:
                if((value & (DataEnable | FromCard)) == DataEnable)
                {
                    left = ReadDoubleWord(DataLength);
                    WriteCard();
                }
                break;
            case ClearFlags:
                sentToNobody &= (value & CommandSent) == 0;
                written &= (value & DataEnd) == 0;
                break;
            }
            // Whatever was written may have changed what the interrupt line depends on.
            if(written && (ReadDoubleWord(Mask) & DataEnd) != 0)
            {
                IRQ.Set(true);
            }
        }

        // The base class wants to know how much there is to write before the command. The
        // F4's driver says it after it, and by then Renode's DMA has already brought all the
        // data: so it waits here, and goes to the card from here.
        private void WriteCard()
        {
            while(left > 0 && toCard.Count > 0)
            {
                RegisteredPeripheral?.WriteData(BitConverter.GetBytes(toCard.Dequeue()));
                left -= 4;
                written = left == 0;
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
                if(written)
                {
                    value |= DataEnd;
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
        private readonly Queue<uint> toCard = new Queue<uint>();
        private uint left;              // bytes that the card waits for
        private bool written;           // it got them all

        private const uint StopTransmission = 12;
        private const long Command = 0x0C;
        private const long DataLength = 0x28;
        private const long DataControl = 0x2C;
        private const long Status = 0x34;
        private const long ClearFlags = 0x38;
        private const long Mask = 0x3C;
        private const long Fifo = 0x80;
        private const uint DataEnable = 1u << 0;
        private const uint FromCard = 1u << 1;
        private const uint WaitForResponse = 3u << 6;
        private const uint CommandTimeout = 1u << 2;
        private const uint CommandSent = 1u << 7;
        private const uint DataEnd = 1u << 8;
        private const uint ReceiveActive = 1u << 13;
        private const uint ReceiveFifoEmpty = 1u << 19;
        private const uint ReceiveDataAvailable = 1u << 21;
    }
}
